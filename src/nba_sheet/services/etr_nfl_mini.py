"""Parse ETR's Early Only, Afternoon Only and Saturday DraftKings lists (docs/browser-snapshot.md#nfl-files)."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, time, timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# The Early Only, Afternoon Only and Saturday slates: Saturday 3:30 PM, Sunday 12:20 PM and 3:25 PM.
MINI_WINDOWS = ((), (), (), (), (), (time(15, 30),), (time(12, 20), time(15, 25)))
MINI_URL = "https://establishtherun.com/early-only-and-afternoon-only-dfs-projections/"
_EASTERN = ZoneInfo("America/New_York")
_MINI_TITLE_PREFIX = "DraftKings NFL DFS Projections - "


def mini_window(eastern: datetime, others: tuple[time, ...], last: timedelta) -> tuple[str, str] | None:
    """Source and start of the open Mini window: it closes when the next window of any source starts.

    ``others`` are that day's Main and Showdown starts. A Mini window sits inside theirs without ending them, so
    Main and Showdown keep the time they had before Mini was added.
    """
    starts = MINI_WINDOWS[eastern.weekday()]
    started = max((start for start in starts if start <= eastern.time()), default=None)
    if started is None:
        return None
    opened = datetime.combine(eastern.date(), started, _EASTERN)
    later = min((start for start in (*starts, *others) if start > started), default=None)
    closed = datetime.combine(eastern.date(), later, _EASTERN) if later else opened + last
    return ("Mini", opened.isoformat()) if eastern < closed else None


class MissingMiniDataset(ValueError):
    """The page has no list of this kind at all."""


class _MiniList(NamedTuple):
    """A DraftKings list on the page: its slate name, update time, data ID and which of that ID's datasets it is."""

    name: str
    stamp: datetime
    dataset_id: str
    index: int


def _mini_lists(html: str) -> list[_MiniList]:
    """Each DraftKings list on the page."""
    soup = BeautifulSoup(html, "html.parser")
    found, seen = [], {}
    for section in soup.select(".dk-early-late-weekly-projections[data-id]"):
        # Every list with this ID counts, taken or not: the index is its place among that ID's datasets on the page.
        dataset_id = str(section["data-id"])
        index = seen[dataset_id] = seen.get(dataset_id, -1) + 1
        title = str(section.get("data-title") or "").strip()
        if not title.startswith("DraftKings"):
            continue
        name = title.removeprefix(_MINI_TITLE_PREFIX).strip() if title.startswith(_MINI_TITLE_PREFIX) else ""
        try:
            stamp = datetime.fromisoformat(str(section["data-updated-at"]))
        except (KeyError, ValueError):
            stamp = None
        if not name or stamp is None or stamp.utcoffset() is None:
            logger.warning("ETR NFL Mini list skipped: unreadable title or time title=%r", title)
            continue
        found.append(_MiniList(name, stamp.astimezone(UTC), dataset_id, index))
    return found


def _row_list(dataset: object) -> list:
    """The dataset's rows; none when it, or its ``rows``, has another shape."""
    rows = dataset.get("rows") if isinstance(dataset, dict) else None
    return rows if isinstance(rows, list) else []


def _mini_rows(html: str, dataset_id: str, index: int) -> list[dict]:
    pattern = rf'\bPROJECTION_DATASET_{re.escape(dataset_id)}\s*=\s*JSON\.parse\(\s*("(?:\\.|[^"\\])*")\s*\)'
    matches = re.findall(pattern, html)
    if index >= len(matches):
        raise ValueError("Missing NFL Mini projection rows")
    rows = _row_list(json.loads(json.loads(matches[index])))
    players = [row for row in rows if isinstance(row, dict) and isinstance(row.get("player"), str)]
    if not players:
        raise ValueError("NFL Mini dataset contains no players")
    # A row whose opponent is not in the list is left out: ETR can leave a stray row from another slate in it.
    teams = {_team(row.get("team")) for row in players}
    return [row for row in players if _team(row.get("opponent")) in teams]


def _team(value: object) -> str:
    return str(value or "").strip().removeprefix("@").strip().upper()


def mini_dataset(html: str) -> tuple[datetime, list[dict]]:
    """Every readable list's rows, each with its slate name and its list's update time; the latest time stands for all."""
    lists = _mini_lists(html)
    if not lists and "dk-early-late-weekly-projections" not in html:
        raise MissingMiniDataset("Missing DraftKings NFL Mini datasets")
    players, stamps = [], []
    for mini in lists:
        try:
            rows = _mini_rows(html, mini.dataset_id, mini.index)
        except ValueError as error:
            logger.warning("ETR NFL Mini list skipped: slate=%r error=%s", mini.name, error)
            continue
        players += [{**row, "slate": mini.name, "updatedAt": mini.stamp.isoformat()} for row in rows]
        stamps.append(mini.stamp)
    if not players:
        raise ValueError("NFL Mini page has no readable DraftKings list")
    return max(stamps), players
