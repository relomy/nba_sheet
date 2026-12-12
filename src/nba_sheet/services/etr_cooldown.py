"""Persisted ETR cooldown: when NBA Sheet may next contact ETR, and the outcome of the last attempt."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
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


class EtrCooldown:
    """Read the state once in `begin`, write it in `begin` and again when the outcome is recorded."""

    def __init__(self, path: str | Path, clock: Callable[[], datetime]) -> None:
        self._path = Path(path)
        self._clock = clock
        self._state = self._empty()

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {
            "version": STATE_VERSION,
            "failure_count": 0,
            "last_category": None,
            "last_attempt_at": None,
            "do_not_contact_before": None,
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
        until_raw = self._state["do_not_contact_before"]
        until = datetime.fromisoformat(until_raw) if until_raw else None
        if until is not None and now < until:
            return CooldownDecision(False, self._state["last_category"], until)
        self._state["last_attempt_at"] = now.isoformat()
        if not self._save():
            return CooldownDecision(False, STATE_WRITE_FAILED, None)
        return CooldownDecision(True)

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
