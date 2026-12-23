"""Build the dashboard's NFL files (docs/browser-snapshot.md#nfl-files) from the NFL publisher's saved rows."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Callable
from pathlib import Path

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.nfl_saved import NflSaved, NflSavedMissing, load_nfl_rows

NFL_FILE_VERSION = 1

logger = logging.getLogger(__name__)

# Main shows ETR's own update time; Showdown has none, so its time is when we fetched it.
_TIME_KIND = {"Main": "etr_updated_at", "Showdown": "fetched_at"}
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
_FIELDS = {"Main": _MAIN_FIELDS, "Showdown": _SHOWDOWN_FIELDS}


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
    return row


def build_nfl_file(saved: NflSaved) -> str:
    """The file's text; the same saved rows always give the same bytes."""
    document = {
        "version": NFL_FILE_VERSION,
        "source": saved.source,
        "time": saved.time.isoformat(),
        "time_kind": _TIME_KIND[saved.source],
        "players": [_row(saved.source, player) for player in saved.players if isinstance(player.get("player"), str)],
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
