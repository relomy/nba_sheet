"""Publish ETR's DraftKings NFL Main dataset during scheduled Eastern-time windows."""

from __future__ import annotations

import fcntl
import json
import logging
import re
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from nba_sheet import config
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

if TYPE_CHECKING:
    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.implementations.etr_service import EtrService
    from nba_sheet.services.pipeline_types import Services

_EASTERN = ZoneInfo("America/New_York")
_WINDOW_MINUTES = 5
_MAIN_WINDOWS = ((), (1000,), (1000,), (1000,), (1000,), (1000, 1200, 1500), (800, 900, 1200, 1245, 1545))
_MAIN_URL = "https://establishtherun.com/draftkings-fanduel-yahoo-projections/"
_HEADERS = [
    "Player",
    "Pos",
    "Team",
    "Opp",
    "Salary",
    "DK Proj",
    "PTS/$1k",
    "Floor",
    "Ceiling",
    "Small Own%",
    "Large Own%",
]
_TERMINAL = {EtrPageCategory.ACCOUNT_BLOCKED, EtrPageCategory.RATE_LIMITED}
logger = logging.getLogger(__name__)


def is_nfl_season(eastern: datetime) -> bool:
    """September through February 15 in Eastern time."""
    return eastern.month >= 9 or eastern.month == 1 or (eastern.month == 2 and eastern.day <= 15)


def nfl_window(now: datetime) -> str | None:
    eastern = now.astimezone(_EASTERN)
    if not is_nfl_season(eastern):
        return None
    for scheduled in _MAIN_WINDOWS[eastern.weekday()]:
        hour, minute = divmod(scheduled, 100)
        if hour == eastern.hour and minute <= eastern.minute < minute + _WINDOW_MINUTES:
            return eastern.replace(minute=minute, second=0, microsecond=0).isoformat()
    return None


def _claim_window(path: Path, window: str) -> bool:
    """Save the attempt before contacting ETR while holding the shared lock."""
    try:
        previous = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        previous = ""
    if previous >= window:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, window)
    return True


def _cell(value: object) -> str:
    return "" if value is None else str(value)


def _ownership(value: object) -> str:
    return "" if value is None else f"{value}%"


def _main_dataset(html: str) -> tuple[datetime, list[list[str]]]:
    soup = BeautifulSoup(html, "html.parser")
    section = soup.select_one(".dk-weekly-projections[data-id][data-updated-at]")
    if section is None:
        raise ValueError("Missing DraftKings NFL Main dataset")
    stamp = datetime.fromisoformat(str(section["data-updated-at"]))
    if stamp.utcoffset() is None:
        raise ValueError("NFL Main timestamp lacks a UTC offset")
    dataset_id = re.escape(str(section["data-id"]))
    pattern = rf'\bPROJECTION_DATASET_{dataset_id}\s*=\s*JSON\.parse\(\s*("(?:\\.|[^"\\])*")\s*\)'
    match = re.search(pattern, html)
    if match is None:
        raise ValueError("Missing NFL Main projection rows")
    players = json.loads(json.loads(match[1]))["rows"]
    if not players:
        raise ValueError("NFL Main dataset contains no DraftKings players")
    return stamp.astimezone(UTC), [_player_row(player) for player in players]


def _player_row(player: dict) -> list[str]:
    salary, projection = player["salary"], player["projection"]
    value = "" if not salary or projection is None else f"{projection * 1000 / salary:.2f}"
    return [
        _cell(player["player"]),
        _cell(player["position"]),
        _cell(player["team"]),
        _cell(player["opponent"]),
        _cell(salary),
        _cell(projection),
        value,
        _cell(player["floor"]),
        _cell(player["ceiling"]),
        _ownership(player.get("smallOwnership")),
        _ownership(player.get("largeOwnership")),
    ]


def _publish_main(html: str, sheet: DfsSheetService) -> None:
    with _nfl_step("parse"):
        stamp, rows = _main_dataset(html)
    with _nfl_step("sheet publication"):
        path = config.etr_cooldown_path().with_suffix(".nfl-publish.lock")
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            _write_if_newer(sheet, stamp, rows)


def _stored_stamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value.strip())
    except ValueError:
        # The former CSV publisher stored a local Eastern label with minute precision.
        local, _, zone = value.strip().rpartition(" ")
        offset = {"EST": "-0500", "EDT": "-0400"}.get(zone)
        if offset is None:
            return None
        local = local.replace(" AM", "AM").replace(" PM", "PM")
        try:
            return datetime.strptime(f"{local} {offset}", "%a, %b %d, %Y %I:%M%p %z")
        except ValueError:
            return None
    return stamp if stamp.utcoffset() is not None else None


def _write_if_newer(sheet: DfsSheetService, stamp: datetime, rows: list[list[str]]) -> None:
    tab = SheetNames.ETR_NFL_PROJECTIONS
    with _nfl_step("sheet read"):
        current = sheet.get_values_from_range("A1:B1", sheet_name=tab)
        prior = _stored_stamp(current[0][1]) if current and len(current[0]) > 1 else None
        if prior is not None and stamp <= prior:
            return
    with _nfl_step("sheet write"):
        sheet.clear_sheet_range(SheetRanges.ETR_NFL_PROJECTIONS_BODY, sheet_name=tab)
        sheet.write_values_to_sheet_range([_HEADERS, *rows], SheetRanges.ETR_NFL_PROJECTIONS_START, sheet_name=tab)
        sheet.write_values_to_sheet_range([["Last Updated", stamp.isoformat()]], "A1:B1", sheet_name=tab)


@contextmanager
def _nfl_step(stage: str):
    try:
        yield
    except Exception as exc:
        exc.add_note(f"ETR NFL step failed: {stage}")
        raise


def publish_nfl_projections(services: Services, now: datetime) -> None:
    if not is_nfl_season(now.astimezone(_EASTERN)):
        logger.info("ETR NFL fetch skipped: off-season")
        return
    window = nfl_window(now)
    if window is None:
        return
    lock = services.etr_cooldown.contact_lock()
    if lock is None:
        logger.info("ETR NFL fetch skipped: shared ETR contact lock held")
        return
    with lock:
        html = _fetch_under_browser_lock(services, window)
    if html is not None:
        _publish_main(html, services.sheet)


def _fetch_under_browser_lock(services: Services, window: str) -> str | None:
    lock = browser_login.acquire_lock(browser_login.LOCK_PATH)
    if lock is None:
        logger.info("ETR NFL fetch skipped: shared ETR browser lock held")
        return None
    with lock:
        return _fetch_window(services, window)


def _record_terminal(services: Services, etr: EtrService) -> bool:
    category = etr.terminal_failure
    if category not in _TERMINAL:
        return False
    logger.warning("ETR NFL fetch stopped: category=%s", category)
    if not services.etr_cooldown.record_independent_failure(category):
        logger.warning("ETR NFL could not persist shared failure cooldown")
    return True


def _fetch_window(services: Services, window: str) -> str | None:
    etr = services.etr_service
    if services.etr_cooldown.contact_hold_active() or etr.terminal_failure is not None:
        logger.info("ETR NFL fetch skipped: shared ETR failure cooldown or terminal response")
        return None
    if etr.login_attempted and not etr.is_logged_in:
        logger.info("ETR NFL fetch skipped: ETR authentication already failed")
        return None
    path = config.etr_cooldown_path().with_suffix(".nfl-window.txt")
    if not _claim_window(path, window):
        logger.info("ETR NFL fetch skipped: window already attempted")
        return None
    if not etr.is_logged_in:
        with _nfl_step("authentication"):
            etr.login()
        if _record_terminal(services, etr):
            return None
        if not etr.is_logged_in:
            logger.warning("ETR NFL fetch skipped: ETR authentication failed")
            return None
    with _nfl_step("transport"):
        response = etr.get(_MAIN_URL)
        if _record_terminal(services, etr):
            return None
        response.raise_for_status()
        return response.text
