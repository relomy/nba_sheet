"""NFL kickoff times from the nflverse schedule (CC BY 4.0, https://github.com/nflverse/nflverse-data).

ETR's NFL data has no date or time, so the uploader looks each game up here. ``gameday`` and ``gametime`` are US Eastern.
A failed fetch never raises: the last good copy is used, and with none there are no times.
"""

from __future__ import annotations

import csv
import io
import logging
import os
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from nba_sheet.services.file_handler import atomic_write_text

SCHEDULE_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.csv"
CACHE_MAX_AGE = timedelta(hours=1)
MAX_DAYS_AFTER = 8
FETCH_TIMEOUT_SECONDS = 30
_EASTERN = ZoneInfo("America/New_York")
_FINAL_REGULAR_WEEK = 18

logger = logging.getLogger(__name__)


def _nflverse_code(code: str) -> str:
    return {"LA": "LAR"}.get(code, code)


def etr_to_schedule_code(code: str) -> str:
    """ETR's team code as the schedule spells it."""
    code = code.strip().upper()
    return {"JAC": "JAX"}.get(code, code)


@dataclass(frozen=True)
class Game:
    teams: frozenset[str]
    day: date
    kickoff: datetime | None


class Schedule:
    def __init__(self, games: Iterable[Game]) -> None:
        self._games = sorted(games, key=lambda game: (game.day, game.kickoff or datetime.min.replace(tzinfo=UTC)))
        self.teams = frozenset(team for game in self._games for team in game.teams)

    def kickoff(self, team: str, opponent: str, on_or_after: date) -> datetime | None:
        """The UTC kickoff of the pair's first game from ``on_or_after`` to ``MAX_DAYS_AFTER`` days later, if known."""
        pair = {etr_to_schedule_code(team), etr_to_schedule_code(opponent)}
        for game in self._games:
            if game.teams == pair and timedelta(0) <= game.day - on_or_after <= timedelta(days=MAX_DAYS_AFTER):
                return game.kickoff
        return None


def _game(row: dict[str, str]) -> Game:
    day = date.fromisoformat(row["gameday"])
    teams = frozenset(_nflverse_code(row[side]) for side in ("away_team", "home_team"))
    clock = row.get("gametime", "").strip()
    kickoff = datetime.combine(day, time.fromisoformat(clock), _EASTERN).astimezone(UTC) if clock else None
    return Game(teams, day, kickoff)


def _rows_and_games(text: str) -> tuple[list[dict[str, str]], list[Game]]:
    try:
        rows = list(csv.DictReader(io.StringIO(text)))
        if not rows:
            raise ValueError("schedule has no games")
        return rows, [_game(row) for row in rows]
    except (csv.Error, TypeError, AttributeError, OverflowError) as error:
        # A truncated or damaged file leaves fields as None, or a date no time zone can hold; it is not a schedule.
        raise ValueError(f"schedule is damaged: {error}") from error


def parse_schedule(text: str) -> Schedule:
    """Read the CSV; raises ``ValueError`` or ``KeyError`` when it is not a schedule."""
    rows, games = _rows_and_games(text)
    final: dict[str, list[int]] = {}
    for index, row in enumerate(rows):
        if row["game_type"] == "REG" and row["week"] == str(_FINAL_REGULAR_WEEK):
            final.setdefault(row["season"], []).append(index)
    # While a season's week 18 games all share one kickoff, nflverse is listing undecided times as 13:00.
    for indexes in final.values():
        if len({games[index].kickoff for index in indexes}) == 1:
            for index in indexes:
                games[index] = Game(games[index].teams, games[index].day, None)
    return Schedule(games)


def _fetch(url: str) -> str:
    response = requests.get(url, timeout=FETCH_TIMEOUT_SECONDS)
    response.raise_for_status()
    return response.text


def _read(path: Path) -> Schedule | None:
    try:
        return parse_schedule(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError) as error:
        logger.warning("NFL_SCHEDULE_CACHE_UNREADABLE path=%s error=%r", path, error)
        return None


def _fresh(path: Path, now: datetime) -> bool:
    try:
        return now - datetime.fromtimestamp(path.stat().st_mtime, UTC) < CACHE_MAX_AGE
    except OSError:
        return False


def load_schedule(cache_path: str | Path, now: datetime, fetch: Callable[[str], str] = _fetch) -> Schedule | None:
    """The schedule, from the cache while it is under an hour old, else fetched; ``None`` when there is none to use."""
    path = Path(cache_path)
    if _fresh(path, now) and (cached := _read(path)) is not None:
        return cached
    try:
        text = fetch(SCHEDULE_URL)
        schedule = parse_schedule(text)
    except (requests.RequestException, OSError, ValueError, KeyError) as error:
        logger.warning("NFL_SCHEDULE_FETCH_FAILED error=%r", error)
        return _read(path)
    try:
        atomic_write_text(path, text)
        os.utime(path, (now.timestamp(), now.timestamp()))
    except OSError as error:
        logger.warning("NFL_SCHEDULE_CACHE_WRITE_FAILED path=%s error=%r", path, error)
    return schedule
