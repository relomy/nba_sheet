"""Persisted ETR cooldown: when NBA Sheet may next contact ETR, and the outcome of the last attempt."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import IO, Any

from nba_sheet.clock import Now
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr.browser_login import acquire_lock
from nba_sheet.services.implementations.etr.classifier import TERMINAL_CATEGORIES, EtrPageCategory
from nba_sheet.services.slate_window import (
    COOLDOWN_CAP_PRE,
    COOLDOWN_CAP_SLATE,
    INTERVAL_SLACK,
    PRE_TIP_WINDOW,
    ScheduleUnavailable,
    SlateWindow,
    SlateWindowSource,
    clamp_resume,
    cooldown_cap,
    fetch_interval,
    in_pre_tip_window,
    in_slate_window,
    is_after_last_tip,
    nba_release_time,
    no_slate_window,
)

logger = logging.getLogger(__name__)

STATE_VERSION = 1
COOLDOWN_BASE = timedelta(hours=1)
COOLDOWN_FACTOR = 2
ACCOUNT_BLOCKED = "account_blocked"
STATE_WRITE_FAILED = "state_write_failed"
CONTACT_LOCK_HELD = "contact_lock_held"
INTERVAL_NOT_ELAPSED = "interval_not_elapsed"
AFTER_LAST_TIP = "after_last_tip"
NBA_SCHEDULE = "nba_schedule"
LOGIN_FAILED = "requests_login_failed"


def _backoff(count: int, cap: timedelta = COOLDOWN_CAP_PRE) -> timedelta:
    """The cooldown after `count` consecutive failures: base, doubling, up to `cap`."""
    return min(COOLDOWN_BASE * COOLDOWN_FACTOR ** (count - 1), cap)


def _cap(window: SlateWindow | None, known: bool, now: datetime) -> timedelta:
    """The cooldown cap in force; with the schedule unknown the window may be open, so never longer than its cap."""
    return cooldown_cap(window, now) if known else COOLDOWN_CAP_SLATE


def _cap_level() -> int:
    """The failure count at which the schedule first reaches the longest cap."""
    count = 1
    while _backoff(count) < COOLDOWN_CAP_PRE:
        count += 1
    return count


def _aware(value: Any) -> datetime:
    """Parse a timezone-aware ISO string; anything else is a ValueError (or TypeError)."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("naive timestamp")
    return parsed


@dataclass(frozen=True)
class CooldownDecision:
    allowed: bool
    category: str | None = None
    until: datetime | None = None
    pre_tip_override: bool = False  # allowed only by the once-per-slate pre-tip attempt
    nba_release: datetime | None = None  # when another limit extends the wait beyond release


@dataclass(frozen=True)
class AlertView:
    """What the alerts read: the state as of this run, the slate window, now, and the next resume decision."""

    state: CooldownState
    window: SlateWindow | None
    now: datetime
    next_attempt: CooldownDecision


@dataclass(frozen=True)
class CooldownState:
    """The persisted cooldown. Every field is validated on its own, so one bad field loses only itself."""

    failure_count: int = 0
    last_category: str | None = None
    last_attempt_at: datetime | None = None
    do_not_contact_before: datetime | None = None
    independent_failure: bool = False
    pre_tip_attempt_slate: str | None = None  # slate_key of the slate whose pre-tip attempt was used
    pre_tip_attempt_failed: bool = False  # that attempt ended in a failure
    alerted: bool = False  # a failure alert was sent for the current episode (cleared on recovery)
    stale_alerted_slate: str | None = None  # slate_key whose stale-into-lock alert was sent
    failing_alerted_slate: str | None = None  # slate_key whose failing alert was sent (one per slate)
    browser_delivered: bool = False  # the last outcome was a browser delivery, so projections are fresh

    @classmethod
    def from_json(cls, raw: dict[str, Any], source: Path) -> CooldownState:
        """Build from decoded JSON, dropping (and logging) each field that is invalid."""

        def field(name: str, parse: Callable[[Any], Any], default: Any) -> Any:
            value = raw.get(name)
            if value is None:
                return default
            try:
                return parse(value)
            except (ValueError, TypeError) as exc:
                logger.warning("ETR cooldown state at %s: ignoring invalid %s (%s).", source, name, exc)
                return default

        return cls(
            failure_count=field("failure_count", _count, 0),
            last_category=field("last_category", _text, None),
            last_attempt_at=field("last_attempt_at", _aware, None),
            do_not_contact_before=field("do_not_contact_before", _aware, None),
            independent_failure=field("independent_failure", _flag, False),
            pre_tip_attempt_slate=field("pre_tip_attempt_slate", _text, None),
            pre_tip_attempt_failed=field("pre_tip_attempt_failed", _flag, False),
            alerted=field("alerted", _flag, False),
            stale_alerted_slate=field("stale_alerted_slate", _text, None),
            failing_alerted_slate=field("failing_alerted_slate", _text, None),
            browser_delivered=field("browser_delivered", _flag, False),
        )

    def to_json(self) -> dict[str, Any]:
        def iso(value: datetime | None) -> str | None:
            return value.isoformat() if value is not None else None

        return {
            "version": STATE_VERSION,
            "failure_count": self.failure_count,
            "last_category": self.last_category,
            "last_attempt_at": iso(self.last_attempt_at),
            "do_not_contact_before": iso(self.do_not_contact_before),
            "independent_failure": self.independent_failure,
            "pre_tip_attempt_slate": self.pre_tip_attempt_slate,
            "pre_tip_attempt_failed": self.pre_tip_attempt_failed,
            "alerted": self.alerted,
            "stale_alerted_slate": self.stale_alerted_slate,
            "failing_alerted_slate": self.failing_alerted_slate,
            "browser_delivered": self.browser_delivered,
        }


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("not a non-negative integer")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("not a string")
    return value


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise TypeError("not a boolean")
    return value


def _override_available(state: CooldownState, window: SlateWindow | None, now: datetime) -> bool:
    """In the pre-tip window with this slate's one attempt still unused."""
    return window is not None and in_pre_tip_window(window, now) and state.pre_tip_attempt_slate != window.slate_key


def _stored_resume(
    state: CooldownState, now: datetime, window: SlateWindow | None, schedule_known: bool
) -> datetime | None:
    """Apply the NBA schedule cap to holds that originated in an NBA attempt."""
    if state.do_not_contact_before is None or state.independent_failure:
        return state.do_not_contact_before
    return _nba_resume(state, now, window, schedule_known, state.do_not_contact_before)


def _nba_resume(
    state: CooldownState, now: datetime, window: SlateWindow | None, schedule_known: bool, resume: datetime
) -> datetime:
    until = clamp_resume(window, now, resume)
    if in_slate_window(window, now) or not schedule_known:
        until = min(until, (state.last_attempt_at or now) + COOLDOWN_CAP_SLATE)
    return until


def _failure_resume(window: SlateWindow | None, now: datetime, wait: timedelta, independent: bool) -> datetime:
    until = now + wait
    return until if independent else clamp_resume(window, now, until)


def _contact_limit(
    state: CooldownState, now: datetime, window: SlateWindow | None, schedule_known: bool
) -> tuple[datetime | None, str | None]:
    until, category = _stored_resume(state, now, window, schedule_known), state.last_category
    if state.last_attempt_at is not None:
        interval_until = state.last_attempt_at + fetch_interval(window, now)
        if interval_until - INTERVAL_SLACK > now and (until is None or interval_until > until):
            terminal_active = until is not None and now < until and category in TERMINAL_CATEGORIES
            return interval_until, category if terminal_active else INTERVAL_NOT_ELAPSED
    return until, category


def decide(
    state: CooldownState, now: datetime, window: SlateWindow | None, schedule_known: bool = True
) -> CooldownDecision:
    """Pure: may ETR be contacted at `now`? The later of the cooldown and the minimum interval wins.

    After last tip nothing is allowed. Before the window opens, a stored resume time is clamped to its start.
    Inside the window, or with the schedule unknown, a hold recorded by an NBA attempt never runs past
    that attempt plus the slate cap. Holds recorded by an independent NFL attempt retain their expiry.
    In the 15 min before first tip, one attempt per slate overrides the interval and non-terminal cooldowns.
    """
    if is_after_last_tip(window, now):
        return CooldownDecision(False, AFTER_LAST_TIP, None)
    until, category = _contact_limit(state, now, window, schedule_known)
    if until is not None and now < until:
        if category not in TERMINAL_CATEGORIES and _override_available(state, window, now):
            return CooldownDecision(True, pre_tip_override=True)
        return CooldownDecision(False, category, until)
    return CooldownDecision(True)


def _resume_after_release(state: CooldownState, release: datetime, window: SlateWindow | None, known: bool) -> datetime:
    candidate = release
    boundaries = () if window is None else (window.start, window.first_tip - PRE_TIP_WINDOW)
    for boundary in boundaries:
        if boundary <= candidate:
            continue
        decision = decide(state, candidate, window, known)
        if decision.until is None:
            return candidate
        if boundary < decision.until:
            candidate = boundary
        else:
            candidate = decision.until
    return decide(state, candidate, window, known).until or candidate


class EtrCooldown:
    """Read the state once in `begin`, write it in `begin` and again when the outcome is recorded."""

    def __init__(
        self,
        path: str | Path,
        clock: Now,
        slate_window: SlateWindowSource = no_slate_window,
        *,
        nba_scheduling: bool = False,
    ) -> None:
        """`slate_window(now)` gives the day's slate window, or None for the daytime rule."""
        self._path = Path(path)
        # A callable, not a value: the cooldown reads time at `begin` and again when the outcome is recorded.
        self._clock = clock
        self._slate_window = slate_window
        self._nba_scheduling = nba_scheduling
        self._state = CooldownState()
        self._override_slate: str | None = None  # set when this run's attempt is the pre-tip override
        self._before_override: tuple[str | None, bool] = (None, False)  # the pre-tip marker before this run's override
        self._lookup: tuple[SlateWindow | None, bool] | None = None  # this run's schedule lookup
        self._attempt_base: int | None = None  # failure_count before this run's first failure; one attempt counts once

    def _window(self, now: datetime) -> tuple[SlateWindow | None, bool]:
        """(window, schedule_known), looked up once per run; an unavailable schedule gives (None, False)."""
        if self._lookup is None:
            try:
                self._lookup = (self._slate_window(now), True)
            except ScheduleUnavailable:
                self._lookup = (None, False)
        return self._lookup

    def _load(self) -> CooldownState:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != STATE_VERSION:
                raise ValueError("unknown shape or version")
        except FileNotFoundError:
            return CooldownState()
        except (OSError, ValueError) as exc:
            logger.warning("ETR cooldown state at %s is unusable (%s); treating as no history.", self._path, exc)
            return CooldownState()
        return CooldownState.from_json(raw, self._path)

    def _save(self) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self._path, json.dumps(self._state.to_json(), indent=2))
            return True
        except (OSError, TypeError, ValueError) as exc:
            logger.error("Failed to write ETR cooldown state to %s: %s", self._path, exc)
            return False

    def _update(self, **changes: Any) -> bool:
        self._state = replace(self._state, **changes)
        return self._save()

    def _decision(
        self, state: CooldownState, now: datetime, window: SlateWindow | None, known: bool
    ) -> CooldownDecision:
        decision = decide(state, now, window, known)
        if not self._nba_scheduling or decision.category == AFTER_LAST_TIP:
            return decision
        release = nba_release_time(now, window, known)
        if release is None:
            return CooldownDecision(False, NBA_SCHEDULE)
        if now < release:
            next_attempt = _resume_after_release(state, release, window, known)
            if next_attempt != release:
                return CooldownDecision(False, NBA_SCHEDULE, next_attempt, nba_release=release)
            return CooldownDecision(False, NBA_SCHEDULE, release)
        return decision

    def begin(self) -> CooldownDecision:
        """May ETR be contacted now? If so, record the attempt time first (fail closed if that cannot be saved)."""
        self._state = self._load()
        self._lookup = None
        self._attempt_base = None
        now = self._clock()
        window, known = self._window(now)
        decision = self._decision(self._state, now, window, known)
        if not decision.allowed:
            return decision
        changes: dict[str, Any] = {"last_attempt_at": now}
        if window is not None and decision.pre_tip_override:
            self._override_slate = window.slate_key
            self._before_override = (self._state.pre_tip_attempt_slate, self._state.pre_tip_attempt_failed)
            changes.update(pre_tip_attempt_slate=self._override_slate, pre_tip_attempt_failed=False)
        if not self._update(**changes):
            if decision.pre_tip_override:
                logger.error("ETR pre-tip attempt proceeds although its marker could not be saved.")
                return decision
            return CooldownDecision(False, STATE_WRITE_FAILED, None)
        return decision

    def peek(self) -> CooldownDecision:
        """The decision `begin` would make now (cooldown or minimum interval), without writing any state."""
        self._lookup = None
        now = self._clock()
        window, known = self._window(now)
        return self._decision(self._load(), now, window, known)

    def contact_hold_active(self) -> bool:
        """Check the persisted failure hold for independently scheduled NFL requests."""
        until = self._load().do_not_contact_before
        return until is not None and self._clock() < until

    def independent_contact_hold(self) -> CooldownDecision | None:
        """Return any active NFL hold."""
        state = self._load()
        until = state.do_not_contact_before
        if state.independent_failure and until is not None and self._clock() < until:
            return CooldownDecision(False, state.last_category, until)
        return None

    def contact_lock(self) -> IO[Any] | None:
        """Lock account contact and cooldown writes."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        return acquire_lock(str(self._path.with_suffix(".contact.lock")))

    def record_independent_failure(self, category: str) -> bool:
        """Record an NFL failure without reusing the NBA attempt or its pre-tip marker."""
        self._state = self._load()
        self._attempt_base = None
        self._override_slate = None
        return self._fail(category, outcome_known=True, independent=True)

    def pre_tip_attempt_failed(self) -> bool:
        """Did the pre-tip attempt of the current slate fail? (Read by the alerts; False before any outcome.)"""
        window, _ = self._window(self._clock())
        state = self._state if self._override_slate else self._load()
        return window is not None and state.pre_tip_attempt_slate == window.slate_key and state.pre_tip_attempt_failed

    def alert_view(self) -> AlertView:
        """The inputs for deciding which alert is due, as of this run."""
        now = self._clock()
        window, known = self._window(now)
        next_attempt = self._decision(self._load(), now, window, known)
        return AlertView(self._state, window, now, next_attempt)

    def record_alert(self, **changes: Any) -> bool:
        """Update alert markers under the contact lock."""
        lock = self.contact_lock()
        if lock is None:
            return False
        with lock:
            self._state = self._load()
            return self._update(**changes)

    def release_pre_tip(self) -> bool:
        """Give back this run's pre-tip override when ETR was never contacted, so the slate keeps its real attempt."""
        if not self._override_slate:
            return True
        self._override_slate = None
        slate, failed = self._before_override
        return self._update(pre_tip_attempt_slate=slate, pre_tip_attempt_failed=failed)

    def record_success(self) -> bool:
        """Clear the cooldown. False when the state could not be written."""
        return self._update(
            failure_count=0,
            last_category=None,
            do_not_contact_before=None,
            independent_failure=False,
            pre_tip_attempt_failed=False,
            browser_delivered=False,
        )

    def record_browser_delivery(self) -> bool:
        """The browser supplied the projections: alerts treat it as recovery; the cooldown is untouched.

        Stays set until the next success or failure. False when the state could not be written.
        """
        return self._update(browser_delivered=True)

    def record_login_failure(self) -> bool:
        """The requests login failed: start or extend the shared cooldown, whatever the browser fallback then does."""
        return self._fail(LOGIN_FAILED, outcome_known=False)

    def record_failure(self, category: str) -> bool:
        """Extend the cooldown, within the cap and window in force now. False when the state could not be written.

        Failures within one attempt (a login failure, then the browser's) count once; the later category wins.
        """
        return self._fail(category, outcome_known=True)

    def _fail(self, category: str, *, outcome_known: bool, independent: bool = False) -> bool:
        now = self._clock()
        window, known = self._window(now)
        cap = _cap(window, known, now)
        if self._attempt_base is None:
            self._attempt_base = self._state.failure_count
        count = self._attempt_base + 1
        wait = _backoff(count, cap)
        if category in (ACCOUNT_BLOCKED, EtrPageCategory.RESPONSE_UNINSPECTABLE):
            count, wait = max(count, _cap_level()), cap
        until = _failure_resume(window, now, wait, independent)
        changes: dict[str, Any] = {"browser_delivered": False}
        if self._override_slate and outcome_known:
            changes["pre_tip_attempt_failed"] = True
        return self._update(
            failure_count=count,
            last_category=category,
            do_not_contact_before=until,
            independent_failure=independent,
            **changes,
        )
