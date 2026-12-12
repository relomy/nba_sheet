"""Persisted ETR cooldown: when NBA Sheet may next contact ETR, and the outcome of the last attempt."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import Any, Callable

from nba_sheet.services.file_handler import atomic_write_text

logger = logging.getLogger(__name__)

STATE_VERSION = 1
COOLDOWN_BASE = timedelta(hours=1)
COOLDOWN_FACTOR = 2
COOLDOWN_CAP = timedelta(hours=12)
COOLDOWN_BLOCK = COOLDOWN_CAP
ACCOUNT_BLOCKED = "account_blocked"
STATE_WRITE_FAILED = "state_write_failed"
INTERVAL_NOT_ELAPSED = "interval_not_elapsed"
LOGIN_FAILED = "requests_login_failed"
# (first local hour of the window, minimum minutes between ETR contact attempts), ascending by hour.
FETCH_INTERVALS = ((0, timedelta(minutes=60)), (10, timedelta(minutes=15)), (18, timedelta(minutes=5)))


def fetch_interval(local_now: datetime) -> timedelta:
    """The minimum gap between ETR contact attempts for the local hour of `local_now`."""
    return [gap for start, gap in FETCH_INTERVALS if local_now.hour >= start][-1]


def _cap_level() -> int:
    """The failure count at which the schedule first reaches the cap."""
    count = 1
    while COOLDOWN_BASE * COOLDOWN_FACTOR ** (count - 1) < COOLDOWN_CAP:
        count += 1
    return count


@dataclass(frozen=True)
class CooldownDecision:
    allowed: bool
    category: str | None = None
    until: datetime | None = None


def decide(state: dict[str, Any], now: datetime, local_tz: tzinfo | None) -> CooldownDecision:
    """Pure: may ETR be contacted at `now`? The later of the cooldown and the minimum interval wins."""
    until_raw = state["do_not_contact_before"]
    until = datetime.fromisoformat(until_raw) if until_raw else None
    category = state["last_category"]
    last_raw = state["last_attempt_at"]
    if last_raw:
        interval_until = datetime.fromisoformat(last_raw) + fetch_interval(now.astimezone(local_tz))
        if interval_until > now and (until is None or interval_until > until):
            until, category = interval_until, INTERVAL_NOT_ELAPSED
    if until is not None and now < until:
        return CooldownDecision(False, category, until)
    return CooldownDecision(True)


def decide_login(state: dict[str, Any], now: datetime) -> CooldownDecision:
    """Pure: may the requests login run at `now`, given its own failure backoff?"""
    until_raw = state["login_do_not_contact_before"]
    until = datetime.fromisoformat(until_raw) if until_raw else None
    if until is not None and now < until:
        return CooldownDecision(False, LOGIN_FAILED, until)
    return CooldownDecision(True)


class EtrCooldown:
    """Read the state once in `begin`, write it in `begin` and again when the outcome is recorded."""

    def __init__(self, path: str | Path, clock: Callable[[], datetime], local_tz: tzinfo | None = None) -> None:
        """`local_tz` picks the fetch-interval window; None means the machine's local zone."""
        self._path = Path(path)
        self._clock = clock
        self._local_tz = local_tz
        self._state = self._empty()

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {
            "version": STATE_VERSION,
            "failure_count": 0,
            "last_category": None,
            "last_attempt_at": None,
            "do_not_contact_before": None,
            "login_failure_count": 0,
            "login_do_not_contact_before": None,
        }

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or raw.get("version") != STATE_VERSION:
                raise ValueError("unknown shape or version")
            state = {**self._empty(), **raw}
            if state["do_not_contact_before"] is not None:
                datetime.fromisoformat(state["do_not_contact_before"])
            int(state["failure_count"])
            int(state["login_failure_count"])
            if state["login_do_not_contact_before"] is not None:
                datetime.fromisoformat(state["login_do_not_contact_before"])
            if state["last_attempt_at"] is not None:
                datetime.fromisoformat(state["last_attempt_at"])
            return state
        except FileNotFoundError:
            return self._empty()
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("ETR cooldown state at %s is unusable (%s); treating as no history.", self._path, exc)
            return self._empty()

    def _save(self) -> bool:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self._path, json.dumps(self._state, indent=2))
            return True
        except Exception as exc:
            logger.error("Failed to write ETR cooldown state to %s: %s", self._path, exc)
            return False

    def begin(self) -> CooldownDecision:
        """May ETR be contacted now? If so, record the attempt time first (fail closed if that cannot be saved)."""
        self._state = self._load()
        now = self._clock()
        decision = decide(self._state, now, self._local_tz)
        if not decision.allowed:
            return decision
        self._state["last_attempt_at"] = now.isoformat()
        if not self._save():
            return CooldownDecision(False, STATE_WRITE_FAILED, None)
        return CooldownDecision(True)

    def login_allowed(self) -> bool:
        """May the requests login run? It has its own failure counter, separate from the overall cooldown."""
        return decide_login(self._state, self._clock()).allowed

    def record_login_success(self) -> None:
        self._state.update(login_failure_count=0, login_do_not_contact_before=None)
        self._save()

    def record_login_failure(self) -> None:
        count = int(self._state["login_failure_count"]) + 1
        wait = min(COOLDOWN_BASE * COOLDOWN_FACTOR ** (count - 1), COOLDOWN_CAP)
        self._state.update(login_failure_count=count, login_do_not_contact_before=(self._clock() + wait).isoformat())
        self._save()

    def peek(self) -> CooldownDecision:
        """The decision `begin` would make now (cooldown or minimum interval), without writing any state."""
        return decide(self._load(), self._clock(), self._local_tz)

    def peek_login(self) -> CooldownDecision:
        """Whether the requests login is in its own backoff now, without writing any state."""
        return decide_login(self._load(), self._clock())

    def record_success(self) -> None:
        self._state.update(failure_count=0, last_category=None, do_not_contact_before=None)
        self._save()

    def record_failure(self, category: str) -> None:
        count = int(self._state["failure_count"]) + 1
        if category == ACCOUNT_BLOCKED:
            count = max(count, _cap_level())
            wait = COOLDOWN_BLOCK
        else:
            wait = min(COOLDOWN_BASE * COOLDOWN_FACTOR ** (count - 1), COOLDOWN_CAP)
        self._state.update(
            failure_count=count,
            last_category=category,
            do_not_contact_before=(self._clock() + wait).isoformat(),
        )
        self._save()
