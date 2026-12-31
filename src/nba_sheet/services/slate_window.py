"""The day's slate window: when ETR fetch timing is fast, slow or off, from first and last tip."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

SLATE_LEAD = timedelta(minutes=60)
FETCH_INTERVAL_SLATE = timedelta(minutes=5)
FETCH_INTERVAL_PRE = timedelta(minutes=15)
INTERVAL_SLACK = timedelta(seconds=30)  # cron start-time jitter must not make a run one interval later skip
COOLDOWN_CAP_SLATE = timedelta(minutes=30)
COOLDOWN_CAP_PRE = timedelta(hours=4)
PRE_TIP_WINDOW = timedelta(minutes=15)
_EASTERN = ZoneInfo("America/New_York")

TipoffSource = Callable[[date], Mapping[str, datetime]]
SlateWindowSource = Callable[[datetime], "SlateWindow | None"]


class ScheduleUnavailable(Exception):
    """The day's schedule could not be read (as opposed to a day with no games)."""


@dataclass(frozen=True)
class SlateWindow:
    """First and last tip (aware datetimes). `None` in place of a window means a day with no games."""

    first_tip: datetime
    last_tip: datetime

    @property
    def start(self) -> datetime:
        return self.first_tip - SLATE_LEAD

    @property
    def slate_key(self) -> str:
        """The Eastern date of first tip, as ISO text: names the slate."""
        return self.first_tip.astimezone(_EASTERN).date().isoformat()


def no_slate_window(_now: datetime) -> SlateWindow | None:
    return None


def nba_release_time(now: datetime, window: SlateWindow | None, schedule_known: bool) -> datetime | None:
    """Earliest ETR contact for this Eastern date, or None for a confirmed day off."""
    if not schedule_known:
        return datetime.combine(now.astimezone(_EASTERN).date(), time(11, 30), _EASTERN)
    if window is None:
        return None
    eastern_tip = window.first_tip.astimezone(_EASTERN)
    noon = datetime.combine(eastern_tip.date(), time(12), _EASTERN)
    return min(noon, window.first_tip.astimezone(UTC) - timedelta(minutes=30))


def is_after_last_tip(window: SlateWindow | None, now: datetime) -> bool:
    return window is not None and now >= window.last_tip


def in_slate_window(window: SlateWindow | None, now: datetime) -> bool:
    return window is not None and window.start <= now < window.last_tip


def in_pre_tip_window(window: SlateWindow | None, now: datetime) -> bool:
    """The 15 min before first tip."""
    return window is not None and window.first_tip - PRE_TIP_WINDOW <= now < window.first_tip


def fetch_interval(window: SlateWindow | None, now: datetime) -> timedelta:
    """Minimum gap between ETR contact attempts at `now`."""
    return FETCH_INTERVAL_SLATE if in_slate_window(window, now) else FETCH_INTERVAL_PRE


def cooldown_cap(window: SlateWindow | None, now: datetime) -> timedelta:
    """The longest cooldown allowed at `now`."""
    return COOLDOWN_CAP_SLATE if in_slate_window(window, now) else COOLDOWN_CAP_PRE


def clamp_resume(window: SlateWindow | None, now: datetime, until: datetime) -> datetime:
    """Before the window opens, a resume time never extends past its start."""
    if window is not None and now < window.start:
        return min(until, window.start)
    return until


def resolve_day_tipoffs(
    now: datetime, read_cache: TipoffSource, fetch_schedule: TipoffSource
) -> Mapping[str, datetime]:
    """Each team's tip-off on the Eastern day of `now`: the schedule cache, then the schedule service, never ETR.

    No games gives an empty mapping. A schedule failure raises ScheduleUnavailable.
    """
    slate_date = now.astimezone(_EASTERN).date()
    try:
        return read_cache(slate_date) or fetch_schedule(slate_date)
    except Exception as exc:
        raise ScheduleUnavailable(str(exc)) from exc


def resolve_slate_window(now: datetime, read_cache: TipoffSource, fetch_schedule: TipoffSource) -> SlateWindow | None:
    """First and last tip of the Eastern day of `now`: the schedule cache, then the schedule service, never ETR.

    No games gives None (the daytime rule). A schedule failure is logged at WARNING and raises ScheduleUnavailable.
    """
    try:
        tipoffs = resolve_day_tipoffs(now, read_cache, fetch_schedule)
    except ScheduleUnavailable as exc:
        logger.warning("Slate window unavailable (%s); ETR timing falls back to the daytime interval.", exc)
        raise
    if not tipoffs:
        return None
    return SlateWindow(first_tip=min(tipoffs.values()), last_tip=max(tipoffs.values()))


def production_slate_window(now: datetime) -> SlateWindow | None:
    """The slate window from the schedule cache, falling back to the NBA schedule service."""
    from nba_sheet.services.implementations.schedule import nba_schedule_service as schedule

    return resolve_slate_window(
        now,
        lambda day: schedule.read_cached_tipoffs(day, logger, require_complete=True),
        lambda day: schedule.get_team_tipoffs_strict(day, logger=logger, now=now),
    )


def production_day_tipoffs(now: datetime) -> Mapping[str, datetime]:
    """Today's tip-off per team, from the schedule cache, falling back to the NBA schedule service."""
    from nba_sheet.services.implementations.schedule import nba_schedule_service as schedule

    return resolve_day_tipoffs(
        now,
        lambda day: schedule.read_cached_tipoffs(day, logger, require_complete=True),
        lambda day: schedule.get_team_tipoffs_strict(day, logger=logger, now=now),
    )
