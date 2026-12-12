"""Persisted ETR cooldown: when NBA Sheet may next contact ETR, and the outcome of the last attempt."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.slate_window import (
    COOLDOWN_CAP_PRE,
    SlateWindow,
    SlateWindowSource,
    clamp_resume,
    cooldown_cap,
    fetch_interval,
    is_after_last_tip,
    no_slate_window,
)

logger = logging.getLogger(__name__)

STATE_VERSION = 1
COOLDOWN_BASE = timedelta(hours=1)
COOLDOWN_FACTOR = 2
ACCOUNT_BLOCKED = "account_blocked"
STATE_WRITE_FAILED = "state_write_failed"
INTERVAL_NOT_ELAPSED = "interval_not_elapsed"
AFTER_LAST_TIP = "after_last_tip"
LOGIN_FAILED = "requests_login_failed"


def _backoff(count: int, cap: timedelta = COOLDOWN_CAP_PRE) -> timedelta:
    """The cooldown after `count` consecutive failures: base, doubling, up to `cap`."""
    return min(COOLDOWN_BASE * COOLDOWN_FACTOR ** (count - 1), cap)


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


@dataclass(frozen=True)
class CooldownState:
    """The persisted cooldown. Every field is validated on its own, so one bad field loses only itself."""

    failure_count: int = 0
    last_category: str | None = None
    last_attempt_at: datetime | None = None
    do_not_contact_before: datetime | None = None
    login_failure_count: int = 0
    login_do_not_contact_before: datetime | None = None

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
            login_failure_count=field("login_failure_count", _count, 0),
            login_do_not_contact_before=field("login_do_not_contact_before", _aware, None),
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
            "login_failure_count": self.login_failure_count,
            "login_do_not_contact_before": iso(self.login_do_not_contact_before),
        }


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("not a non-negative integer")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("not a string")
    return value


def decide(state: CooldownState, now: datetime, window: SlateWindow | None) -> CooldownDecision:
    """Pure: may ETR be contacted at `now`? The later of the cooldown and the minimum interval wins.

    After last tip nothing is allowed. Before the window opens, a stored resume time is clamped to its start.
    """
    if is_after_last_tip(window, now):
        return CooldownDecision(False, AFTER_LAST_TIP, None)
    until = state.do_not_contact_before
    category = state.last_category
    if until is not None:
        until = clamp_resume(window, now, until)
    if state.last_attempt_at is not None:
        interval_until = state.last_attempt_at + fetch_interval(window, now)
        if interval_until > now and (until is None or interval_until > until):
            until, category = interval_until, INTERVAL_NOT_ELAPSED
    if until is not None and now < until:
        return CooldownDecision(False, category, until)
    return CooldownDecision(True)


def decide_login(state: CooldownState, now: datetime) -> CooldownDecision:
    """Pure: may the requests login run at `now`, given its own failure backoff?"""
    until = state.login_do_not_contact_before
    if until is not None and now < until:
        return CooldownDecision(False, LOGIN_FAILED, until)
    return CooldownDecision(True)


class EtrCooldown:
    """Read the state once in `begin`, write it in `begin` and again when the outcome is recorded."""

    def __init__(
        self, path: str | Path, clock: Callable[[], datetime], slate_window: SlateWindowSource = no_slate_window
    ) -> None:
        """`slate_window(now)` gives the day's slate window, or None for the daytime rule."""
        self._path = Path(path)
        self._clock = clock
        self._slate_window = slate_window
        self._state = CooldownState()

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
        except Exception as exc:
            logger.error("Failed to write ETR cooldown state to %s: %s", self._path, exc)
            return False

    def _update(self, **changes: Any) -> bool:
        self._state = replace(self._state, **changes)
        return self._save()

    def begin(self) -> CooldownDecision:
        """May ETR be contacted now? If so, record the attempt time first (fail closed if that cannot be saved)."""
        self._state = self._load()
        now = self._clock()
        decision = decide(self._state, now, self._slate_window(now))
        if not decision.allowed:
            return decision
        if not self._update(last_attempt_at=now):
            return CooldownDecision(False, STATE_WRITE_FAILED, None)
        return CooldownDecision(True)

    def login_allowed(self) -> bool:
        """May the requests login run? It has its own failure counter, separate from the overall cooldown."""
        return decide_login(self._state, self._clock()).allowed

    def record_login_success(self) -> bool:
        """Clear the login counter. False when the state could not be written."""
        return self._update(login_failure_count=0, login_do_not_contact_before=None)

    def record_login_failure(self) -> bool:
        """Back the requests login off. False when the state could not be written."""
        now = self._clock()
        window = self._slate_window(now)
        count = self._state.login_failure_count + 1
        until = clamp_resume(window, now, now + _backoff(count, cooldown_cap(window, now)))
        return self._update(login_failure_count=count, login_do_not_contact_before=until)

    def peek(self) -> CooldownDecision:
        """The decision `begin` would make now (cooldown or minimum interval), without writing any state."""
        now = self._clock()
        return decide(self._load(), now, self._slate_window(now))

    def peek_login(self) -> CooldownDecision:
        """Whether the requests login is in its own backoff now, without writing any state."""
        return decide_login(self._load(), self._clock())

    def record_success(self) -> bool:
        """Clear the cooldown. False when the state could not be written."""
        return self._update(failure_count=0, last_category=None, do_not_contact_before=None)

    def record_failure(self, category: str) -> bool:
        """Extend the cooldown, within the cap and window in force now. False when the state could not be written."""
        now = self._clock()
        window = self._slate_window(now)
        cap = cooldown_cap(window, now)
        count = self._state.failure_count + 1
        wait = _backoff(count, cap)
        if category == ACCOUNT_BLOCKED:
            count, wait = max(count, _cap_level()), cap
        until = clamp_resume(window, now, now + wait)
        return self._update(failure_count=count, last_category=category, do_not_contact_before=until)
