"""The ETR status file: when each dataset was last checked, how that went and when the next check is due.

The pipeline writes it and the uploader publishes it; the contract is ``docs/etr-status.md``. Reporting
reads the ETR cooldown and never changes when ETR is contacted, and a failure here is only logged.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal

from nba_sheet.clock import Now
from nba_sheet.services.etr_cooldown import AFTER_LAST_TIP, NBA_SCHEDULE, EtrCooldown
from nba_sheet.services.etr_nfl_windows import EASTERN, is_nfl_season, open_windows, window_starts
from nba_sheet.services.etr_outcome import (
    Delivered,
    EtrOutcome,
    EtrUpdate,
    Failed,
    LastEtrCheck,
    LockHeld,
    NotAttempted,
    NotPublished,
)
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr.browser_login import acquire_lock

if TYPE_CHECKING:
    from nba_sheet.services.etr_nfl_state import NflState

STATUS_VERSION = 1
LOCK_WAIT_SECONDS = 1.0  # a hung holder must not stall the projections run
# The pipeline's cron runs at least every 5 minutes all day and the uploader every 5; this leaves room for a slow
# browser fetch and for the upload after it.
OVERDUE_AFTER = timedelta(minutes=20)
_NFL_SOURCES = ("Main", "Mini", "Showdown")
_SEARCH_DAYS = 250  # longer than the off-season

logger = logging.getLogger(__name__)

Checks = Literal["running", "paused", "closed"]


@dataclass(frozen=True)
class NflCheck:
    """One NFL source's attempt. ``updated_at``: ETR's time on the page (Main, Mini); ``changed_at``: when
    Showdown's content last differed."""

    source: str
    ok: bool
    updated_at: datetime | None = None
    changed_at: datetime | None = None


@dataclass(frozen=True)
class _Report:
    """What this run learned about one dataset; None keeps what the file already says."""

    checks: Checks
    next_check_at: datetime | None
    ok: bool | None = None
    updated_at: datetime | None = None  # read only with ``ok``: it belongs to that successful check
    changed_at: datetime | None = None


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat() if value is not None else None


def _parse_time(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _due(previous: dict[str, Any], report: _Report, now: datetime) -> datetime | None:
    """``nextCheckAt``: a due time that passed with no check since stays, so the browser sees the check is owed."""
    owed = _parse_time(previous.get("nextCheckAt"))
    if report.ok is None and report.checks == "running" and owed is not None and owed <= now:
        return owed
    return report.next_check_at


def _entry(previous: dict[str, Any], report: _Report, now: datetime) -> dict[str, Any]:
    due = _due(previous, report, now)
    result = previous.get("lastResult") if report.ok is None else ("ok" if report.ok else "failed")
    return {
        "checkedAt": _iso(now) if report.ok else previous.get("checkedAt"),
        "lastResult": result,
        "updatedAt": _iso(report.updated_at) if report.ok else previous.get("updatedAt"),
        "checks": report.checks,
        "nextCheckAt": _iso(due),
        "writtenAt": _iso(now),
        # From the earlier of the two: the Pi stops writing, or it writes on while an owed check does not happen.
        "overdueAt": _iso(min(now, due or now) + OVERDUE_AFTER),
        "changedAt": _iso(report.changed_at) or previous.get("changedAt"),
    }


def _nba_result(outcome: EtrOutcome) -> bool | None:
    """Whether the latest check succeeded; None when no check reached a verdict."""
    if isinstance(outcome, Delivered | NotPublished) or (isinstance(outcome, LockHeld) and outcome.not_published):
        return True
    return False if isinstance(outcome, Failed) else None


def _nba_report(cooldown: EtrCooldown, update: EtrUpdate) -> _Report:
    decision, at, held = cooldown.next_contact()
    checks: Checks = "paused" if held else "running"
    if decision.category == AFTER_LAST_TIP or (decision.category == NBA_SCHEDULE and decision.nba_release is None):
        checks = "closed"
    # Only a time ETR's page gave: a skip carries the previous one and a fallback is the run's own "now".
    given = isinstance(update.outcome, Delivered) and not update.updated_at_is_fallback
    return _Report(checks, at, _nba_result(update.outcome), update.updated_at if given else None)


def _last_check(entry: dict[str, Any], outcome: EtrOutcome) -> LastEtrCheck:
    held = entry["checks"] == "paused" and isinstance(outcome, NotAttempted)
    return LastEtrCheck(held or entry["lastResult"] == "failed", _parse_time(entry["checkedAt"]))


def _next_window(source: str, now: datetime, state: NflState, hold: datetime | None) -> datetime | None:
    """The earliest time from ``now`` at which an unchecked window of this source is open and not held."""
    eastern = now.astimezone(EASTERN)
    earliest = max(eastern, hold.astimezone(EASTERN)) if hold else eastern
    for days in range(_SEARCH_DAYS):
        for start in window_starts(source, eastern.date() + timedelta(days=days)):
            at = max(start, earliest)
            window = (source, start.isoformat())
            if is_nfl_season(at) and window in open_windows(at) and not state.window_claimed(window[1], source):
                return at
    return None


def _nfl_report(source: str, now: datetime, state: NflState, hold: datetime | None, check: NflCheck | None) -> _Report:
    at = _next_window(source, now, state, hold)
    checks: Checks = "paused" if hold else "running" if at is not None and at <= now else "closed"
    if check is None:
        return _Report(checks, at)
    return _Report(checks, at, check.ok, check.updated_at, check.changed_at)


class EtrStatus:
    """The local status file. NBA and NFL report separately; each keeps the other's entries."""

    def __init__(self, path: str | Path, clock: Now) -> None:
        self._path = Path(path)
        # A callable, not a value: a report is made after a fetch that can take minutes.
        self._clock = clock

    def report_nba(self, cooldown: EtrCooldown, update: EtrUpdate) -> LastEtrCheck | None:
        """Report NBA after a check or a skip; returns the latest check, or None if reporting failed."""
        with _never_raises():
            sources = self._write({"nba": _nba_report(cooldown, update)}, self._clock())
            return _last_check(sources["nba"], update.outcome)
        return None

    def report_nfl(self, cooldown: EtrCooldown, state: NflState, checked: list[NflCheck]) -> None:
        """Report every NFL source, with this run's attempt if it made one."""
        with _never_raises():
            now = self._clock()
            hold = cooldown.contact_hold_until()
            by_source = {check.source: check for check in checked}
            reports: dict[str, _Report] = {
                s.lower(): _nfl_report(s, now, state, hold, by_source.get(s)) for s in _NFL_SOURCES
            }
            self._write(reports, now)

    def _read_sources(self) -> dict[str, Any]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if data["version"] == STATUS_VERSION:
                return {name: entry for name, entry in data["sources"].items() if isinstance(entry, dict)}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as exc:
            logger.warning("ETR status at %s is unreadable (%s); starting again.", self._path, exc)
        return {}

    def _merged(self, reports: dict[str, _Report], now: datetime) -> dict[str, Any]:
        sources = self._read_sources()
        return sources | {name: _entry(sources.get(name, {}), report, now) for name, report in reports.items()}

    def _write(self, reports: dict[str, _Report], now: datetime) -> dict[str, Any]:
        """Write the reports into the file; returns the entries they make, written or not."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Overlapping cron runs must not lose each other's entries.
        lock = acquire_lock(str(self._path.with_suffix(".lock")), wait_seconds=LOCK_WAIT_SECONDS)
        if lock is None:
            logger.error("ETR_STATUS_WRITE_SKIPPED reason=lock_held path=%s", self._path)
            return self._merged(reports, now)
        with lock:
            sources = self._merged(reports, now)
            atomic_write_text(self._path, json.dumps({"version": STATUS_VERSION, "sources": sources}) + "\n")
        return sources


@contextmanager
def _never_raises() -> Generator[None]:
    """The status is a side report: nothing that goes wrong in it may change the run."""
    try:
        yield
    except Exception:
        logger.exception("ETR_STATUS_WRITE_FAILED")
