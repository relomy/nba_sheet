"""Build the dashboard's NFL files (docs/browser-snapshot.md#nfl-files) from the NFL publisher's saved rows."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.nfl_saved import NflSaved, NflSavedMissing, load_nfl_rows
from nba_sheet.services.nfl_schedule import Schedule, etr_to_schedule_code

NFL_FILE_VERSION = 1

logger = logging.getLogger(__name__)

# Main shows ETR's own update time; Showdown has none, so its time is when we fetched it.
_TIME_KIND = {"Main": "etr_updated_at", "Mini": "etr_updated_at", "Showdown": "fetched_at"}
_MAIN_FIELDS = {
    "player": "player",
    "position": "position",
    "team": "team",
    "opponent": "opponent",
    "salary": "salary",
    "projection": "projection",
    "floor": "floor",
    "ceiling": "ceiling",
    "small_own": "smallOwnership",
    "large_own": "largeOwnership",
}
_SHOWDOWN_FIELDS = {
    "player": "player",
    "position": "position",
    "team": "team",
    "slate": "slate",
    "salary": "salary",
    "projection": "projection",
    "ceiling": "ceiling",
    "total_own": "totalOwnership",
    "cpt_own": "cptOwnership",
    "cpt_salary": "cptSalary",
    "cpt_projection": "cptProjection",
}
# The early, afternoon and Saturday slates have one ownership number and no floor; each list has its own update time.
_MINI_FIELDS = {
    "player": "player",
    "position": "position",
    "team": "team",
    "opponent": "opponent",
    "slate": "slate",
    "salary": "salary",
    "projection": "projection",
    "ceiling": "ceiling",
    "own": "ownership",
}
_FIELDS = {"Main": _MAIN_FIELDS, "Mini": _MINI_FIELDS, "Showdown": _SHOWDOWN_FIELDS}


def _points_per_1k(salary: object, projection: object) -> float | None:
    if not isinstance(salary, int | float) or not salary or not isinstance(projection, int | float):
        return None
    return round(projection * 1000 / salary, 2)


_TEXT = {"player", "position", "team", "opponent", "slate"}


def _readable(name: str, value: object) -> object:
    """What the page can read: text for the text columns, a finite number for the rest, else blank."""
    if name in _TEXT:
        return value if isinstance(value, str) else None
    if isinstance(value, str):
        try:
            value = float(value)
        except ValueError:
            return None
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return value


def _row(source: str, player: dict) -> dict:
    row = {name: _readable(name, player.get(key)) for name, key in _FIELDS[source].items()}
    row["points_per_1k"] = _points_per_1k(row["salary"], row["projection"])
    if source == "Mini" and (updated := _updated_at(player)) is not None:
        row["updated_at"] = updated.isoformat()
    return row


def _updated_at(player: dict) -> datetime | None:
    """The time of the list a Mini row came from, when the row has a readable one."""
    try:
        stamp = datetime.fromisoformat(player["updatedAt"])
    except (KeyError, TypeError, ValueError):
        return None
    return stamp if stamp.utcoffset() is not None else None


def _teams(row: dict) -> tuple[str, str]:
    """The row's team and opponent as schedule codes, blank when the row has none."""
    team, opponent = (row.get(key) for key in ("team", "opponent"))
    return (
        etr_to_schedule_code(team) if isinstance(team, str) else "",
        etr_to_schedule_code(opponent.removeprefix("@")) if isinstance(opponent, str) else "",
    )


def _pairs(source: str, rows: list[dict]) -> list[tuple[str, str]]:
    """Each row's game as two team codes, or a blank pair: Main names its opponent, Showdown only has a two-team slate."""
    if source in ("Main", "Mini"):
        return [_teams(row) for row in rows]
    slate_teams: dict[object, set[str]] = {}
    for row in rows:
        slate_teams.setdefault(row.get("slate"), set()).add(_teams(row)[0])
    pairs: dict[object, tuple[str, str]] = {}
    for slate, teams in slate_teams.items():
        first, *rest = sorted(teams)
        if len(rest) == 1 and first:
            pairs[slate] = (first, rest[0])
    return [pairs.get(row.get("slate"), ("", "")) for row in rows]


def _search_dates(saved: NflSaved, rows: list[dict]) -> list[date]:
    """The ET date each row's kickoff search starts on: the file's time, or for Mini the row's own list's time.

    A Mini list's own time keeps an old list left on the page on its old kickoffs.
    """
    own = [_updated_at(row) if saved.source == "Mini" else None for row in rows]
    return [(stamp or saved.time).astimezone(ZoneInfo("America/New_York")).date() for stamp in own]


def _kickoffs(saved: NflSaved, rows: list[dict], schedule: Schedule) -> list[str | None]:
    """Each row's kickoff as UTC text; unknown, or a game the schedule lacks, is ``None``."""
    dates = _search_dates(saved, rows)
    pairs = _pairs(saved.source, rows)
    for code in sorted({code for pair in pairs for code in pair if code and code not in schedule.teams}):
        logger.warning("NFL_SCHEDULE_UNKNOWN_TEAM team=%s", code)
    kickoffs = [schedule.kickoff(*pair, since) if all(pair) else None for pair, since in zip(pairs, dates, strict=True)]
    return [kickoff.astimezone(UTC).isoformat() if isinstance(kickoff, datetime) else None for kickoff in kickoffs]


def _add_kickoffs(rows: list[dict], kickoffs: list[str | None]) -> None:
    for row, kickoff in zip(rows, kickoffs, strict=True):
        if kickoff is not None:
            row["kickoff"] = kickoff


def build_nfl_file(saved: NflSaved, schedule: Schedule | None = None) -> str:
    """The file's text; the same saved rows and schedule always give the same bytes."""
    players = [player for player in saved.players if isinstance(player.get("player"), str)]
    rows = [_row(saved.source, player) for player in players]
    if schedule is not None:
        _add_kickoffs(rows, _kickoffs(saved, players, schedule))
    document = {
        "version": NFL_FILE_VERSION,
        "source": saved.source,
        "time": saved.time.isoformat(),
        "time_kind": _TIME_KIND[saved.source],
        "players": rows,
    }
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n"


def rebuild_nfl_file(
    saved_path: str | Path, out_path: str | Path, source: str, build: Callable[[NflSaved], str] = build_nfl_file
) -> str | None:
    """Rebuild one source's file from its saved rows and return its text.

    Missing saved rows are logged and skipped, leaving the file as is. Unreadable ones and any build error propagate.
    """
    try:
        saved = load_nfl_rows(saved_path, source)
    except NflSavedMissing as error:
        logger.warning("NFL_FILE_SKIPPED source=%s reason=%s", source, error)
        return None
    text = build(saved)
    atomic_write_text(out_path, text)
    logger.info("NFL_FILE_WRITTEN source=%s path=%s players=%d", source, out_path, len(saved.players))
    return text
