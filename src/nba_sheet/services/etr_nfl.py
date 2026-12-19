"""Publish ETR's DraftKings NFL Main dataset during scheduled Eastern-time windows."""

from __future__ import annotations

import fcntl
import json
import logging
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from nba_sheet import config
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, classify_etr_page
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

if TYPE_CHECKING:
    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.implementations.etr_service import EtrService
    from nba_sheet.services.pipeline_types import Services

_EASTERN = ZoneInfo("America/New_York")
_WINDOW_DURATION = timedelta(minutes=5)
_MAIN_WINDOWS = (
    (),
    (time(10),),
    (time(10),),
    (time(10),),
    (time(10),),
    (time(10), time(12), time(15)),
    (time(8), time(9), time(12), time(12, 45), time(15, 45)),
)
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


def _window_key(eastern: datetime) -> str | None:
    for scheduled in _MAIN_WINDOWS[eastern.weekday()]:
        start = datetime.combine(eastern.date(), scheduled, _EASTERN)
        if start <= eastern < start + _WINDOW_DURATION:
            return start.isoformat()
    return None


@dataclass(frozen=True)
class NflState:
    """NFL attempt storage and locks for browser exclusion and sheet publication."""

    cooldown_path: Path
    browser_lock_path: str

    def claim_window(self, window: str) -> bool:
        """Save the attempt before contacting ETR while holding the NFL attempt lock."""
        path = self.cooldown_path.with_suffix(".nfl-window.txt")
        try:
            previous = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            previous = ""
        if previous >= window:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, window)
        return True

    def browser_lock(self):
        return browser_login.acquire_lock(self.browser_lock_path)

    def attempt_lock(self):
        self.cooldown_path.parent.mkdir(parents=True, exist_ok=True)
        return browser_login.acquire_lock(str(self.cooldown_path.with_suffix(".nfl-attempt.lock")))

    @contextmanager
    def publication_lock(self):
        path = self.cooldown_path.with_suffix(".nfl-publish.lock")
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield


def _cell(value: object) -> str:
    return "" if value is None else str(value)


def _ownership(value: object) -> str:
    return "" if value is None else f"{value}%"


class _MissingDraftKingsDataset(ValueError):
    pass


def _main_dataset(html: str) -> tuple[datetime, list[list[str]]]:
    soup = BeautifulSoup(html, "html.parser")
    section = soup.select_one(".dk-weekly-projections[data-id][data-updated-at]")
    if section is None:
        raise _MissingDraftKingsDataset("Missing DraftKings NFL Main dataset")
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


def _publish_main(html: str, sheet: DfsSheetService, state: NflState) -> None:
    with _nfl_step("parse"):
        try:
            stamp, rows = _main_dataset(html)
        except _MissingDraftKingsDataset:
            if classify_etr_page(html) != EtrPageCategory.SIGN_IN_REQUIRED:
                raise
            logger.warning("ETR NFL fetch skipped: authentication failed category=%s", EtrPageCategory.SIGN_IN_REQUIRED)
            return
    with _nfl_step("sheet publication"), state.publication_lock():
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


def publish_nfl_projections(services: Services, now: datetime, *, state: NflState | None = None) -> None:
    eastern = now.astimezone(_EASTERN)
    if not is_nfl_season(eastern):
        logger.info("ETR NFL fetch skipped: off-season")
        return
    window = _window_key(eastern)
    if window is None:
        return
    state = state or NflState(config.etr_cooldown_path(), browser_login.LOCK_PATH)
    lock = state.attempt_lock()
    if lock is None:
        logger.info("ETR NFL fetch skipped: another NFL attempt is in flight")
        return
    with lock:
        html = _fetch_window(services, window, state)
    if html is not None:
        _publish_main(html, services.sheet, state)


def _admit_nfl_contact(services: Services, state: NflState) -> bool:
    contact = services.etr_cooldown.contact_lock()
    if contact is None:
        logger.info("ETR NFL fetch skipped: shared ETR contact lock held")
        return False
    with contact:
        browser = state.browser_lock()
        if browser is None:
            logger.info("ETR NFL fetch skipped: shared ETR browser lock held")
            return False
        browser.close()
    if services.etr_cooldown.contact_hold_active():
        logger.info("ETR NFL fetch skipped: shared ETR failure cooldown")
        return False
    # Requests already admitted can finish while NBA starts. Relinquishing
    # both locks here keeps NBA login, fetch and browser fallback independent.
    return True


def _record_terminal(services: Services, etr: EtrService) -> bool:
    category = etr.terminal_failure
    if category not in _TERMINAL:
        return False
    logger.warning("ETR NFL fetch stopped: category=%s", category)
    if not services.etr_cooldown.record_independent_failure(category):
        logger.warning("ETR NFL could not persist shared failure cooldown")
    return True


def _fetch_window(services: Services, window: str, state: NflState) -> str | None:
    etr = services.etr_service
    if etr.terminal_failure is not None:
        logger.info("ETR NFL fetch skipped: terminal response")
        return None
    if etr.login_attempted and not etr.is_logged_in:
        logger.info("ETR NFL fetch skipped: ETR authentication already failed")
        return None
    if not _admit_nfl_contact(services, state):
        return None
    if not state.claim_window(window):
        logger.info("ETR NFL fetch skipped: window already attempted")
        return None
    if not _admit_nfl_contact(services, state):
        return None
    if not etr.is_logged_in and not _authenticate(services, state):
        return None
    return _request_main(services, etr)


def _authenticate(services: Services, state: NflState) -> bool:
    etr = services.etr_service
    with _nfl_step("authentication"):
        etr.login()
    if _record_terminal(services, etr):
        return False
    if not etr.is_logged_in:
        logger.warning("ETR NFL fetch skipped: ETR authentication failed")
        return False
    return _admit_nfl_contact(services, state)


def _request_main(services: Services, etr: EtrService) -> str | None:
    with _nfl_step("transport"):
        response = etr.get(_MAIN_URL)
        if _record_terminal(services, etr):
            return None
        response.raise_for_status()
        return response.text
