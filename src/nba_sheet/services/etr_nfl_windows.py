"""When ETR's NFL pages are checked: the season and each day's windows, in Eastern time."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from nba_sheet.services.etr_nfl_mini import MINI_WINDOWS, mini_window

EASTERN = ZoneInfo("America/New_York")
_LAST_WINDOW_DURATION = timedelta(minutes=15)  # to 20:15 kickoff; other windows stay open until the next starts
_MAIN_WINDOWS = (
    (),
    (time(10),),
    (time(10),),
    (time(10),),
    (time(10),),
    (time(10), time(12), time(15)),
    (time(8), time(9), time(12), time(12, 45), time(15, 45)),
)
# The repo has no NFL schedule source and a standalone game can fall on any day, so every day is checked.
# Every window fetches: with several games in a day, ETR may post each one's slate at a different time.
# 19:30 follows inactives for an 8:15 kickoff; 20:00 catches late news.
_SHOWDOWN_DAY = (time(11), time(14), time(17), time(19, 30), time(20))
# Sunday's standalone game is at night, and its Main windows already take the day.
_SHOWDOWN_WINDOWS = (*(_SHOWDOWN_DAY,) * 6, (time(17), time(19, 30), time(20)))


def is_nfl_season(eastern: datetime) -> bool:
    """September through February 15 in Eastern time."""
    return eastern.month >= 9 or eastern.month == 1 or (eastern.month == 2 and eastern.day <= 15)


def _latest_window(eastern: datetime) -> tuple[str, datetime, datetime] | None:
    """Source, start and close of today's latest window to have started. Main wins a shared start time."""
    day = eastern.weekday()
    sources = dict.fromkeys(_SHOWDOWN_WINDOWS[day], "Showdown") | dict.fromkeys(_MAIN_WINDOWS[day], "Main")
    scheduled = max((start for start in sources if start <= eastern.time()), default=None)
    if scheduled is None:
        return None
    start = datetime.combine(eastern.date(), scheduled, EASTERN)
    # An earlier window closes when the next starts, which makes that one the latest; a day bounds it here.
    duration = _LAST_WINDOW_DURATION if scheduled == max(sources) else timedelta(days=1)
    return sources[scheduled], start, start + duration


def _scheduled_source(eastern: datetime) -> tuple[str, str] | None:
    """The source and start of the open window."""
    latest = _latest_window(eastern)
    if latest is None or eastern >= latest[2]:
        return None
    return latest[0], latest[1].isoformat()


def open_windows(eastern: datetime) -> list[tuple[str, str]]:
    """Every open window, the one that started first first: Mini's overlaps Main's or Showdown's without closing it."""
    day = eastern.weekday()
    mini = mini_window(eastern, (*_SHOWDOWN_WINDOWS[day], *_MAIN_WINDOWS[day]), _LAST_WINDOW_DURATION)
    return sorted((window for window in (_scheduled_source(eastern), mini) if window), key=lambda window: window[1])


def window_starts(source: str, day: date) -> list[datetime]:
    """When this source's windows open on a day; Main wins a start it shares with Showdown."""
    weekday = day.weekday()
    starts = {
        "Main": _MAIN_WINDOWS[weekday],
        "Mini": MINI_WINDOWS[weekday],
        "Showdown": tuple(start for start in _SHOWDOWN_WINDOWS[weekday] if start not in _MAIN_WINDOWS[weekday]),
    }[source]
    return [datetime.combine(day, start, EASTERN) for start in starts]
