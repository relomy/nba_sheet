"""Publish ETR's DraftKings NFL Main dataset during scheduled Eastern-time windows."""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import re
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from nba_sheet import config
from nba_sheet.services.etr_nfl_page import EtrPage, handle_unparsed_page
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory
from nba_sheet.services.nfl_saved import NflSavedError, load_nfl_rows, save_nfl_rows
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
# The repo has no NFL schedule source and a standalone game can fall on any day, so every day is checked.
_LATE_SHOWDOWN = time(19, 30)  # after inactives for an 8:15 kickoff
_SHOWDOWN_DAY = (time(11), time(14), time(17), _LATE_SHOWDOWN)
# Sunday's standalone game is at night, and its Main windows already take the day.
_SHOWDOWN_WINDOWS = (*(_SHOWDOWN_DAY,) * 6, (time(17), _LATE_SHOWDOWN))
_MAIN_URL = "https://establishtherun.com/draftkings-fanduel-yahoo-projections/"
_SHOWDOWN_URL = "https://establishtherun.com/draftkings-showdown-and-fanduel-single-game-projections/"
_SHOWDOWN_HEADERS = [
    "Player",
    "Pos",
    "Team",
    "Slate",
    "Salary",
    "DK Proj",
    "PTS/$1k",
    "Ceiling",
    "Total Own%",
    "CPT Own%",
    "CPT Salary",
    "CPT Proj",
]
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


def _window_key(eastern: datetime, windows: tuple = _MAIN_WINDOWS) -> str | None:
    for scheduled in windows[eastern.weekday()]:
        start = datetime.combine(eastern.date(), scheduled, _EASTERN)
        if start <= eastern < start + _WINDOW_DURATION:
            return start.isoformat()
    return None


def _scheduled_source(eastern: datetime) -> tuple[str, str] | None:
    """Main wins whenever both sources are eligible."""
    for source, windows in (("Main", _MAIN_WINDOWS), ("Showdown", _SHOWDOWN_WINDOWS)):
        window = _window_key(eastern, windows)
        if window is not None:
            return source, window
    return None


@dataclass(frozen=True)
class NflState:
    """NFL attempt storage and locks for browser exclusion and sheet publication."""

    cooldown_path: Path
    browser_lock_path: str
    write_saved: Callable[[str | Path, str], None] = atomic_write_text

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

    def record_new_slate(self, day: date) -> None:
        atomic_write_text(self.cooldown_path.with_suffix(".nfl-slate.txt"), day.isoformat())

    def new_slate_saved(self, day: date) -> bool:
        try:
            return self.cooldown_path.with_suffix(".nfl-slate.txt").read_text(encoding="utf-8") == day.isoformat()
        except FileNotFoundError:
            return False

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


def _main_dataset(html: str) -> tuple[datetime, list[dict]]:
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
    return stamp.astimezone(UTC), _main_players(json.loads(json.loads(match[1]))["rows"])


def _main_players(players: list[dict]) -> list[dict]:
    if not players:
        raise ValueError("NFL Main dataset contains no DraftKings players")
    if len(players) == 1 and "message" in players[0]:
        raise ValueError("NFL Main dataset holds only a message row")
    return players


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


def _showdown_row(player: dict) -> list[str]:
    salary, projection = player.get("salary"), player.get("projection")
    value = "" if not salary or projection is None else f"{projection * 1000 / salary:.2f}"
    return [
        _cell(player.get("player")),
        _cell(player.get("position")),
        _cell(player.get("team")),
        _cell(player.get("slate")),
        _cell(salary),
        _cell(projection),
        value,
        _cell(player.get("ceiling")),
        _ownership(player.get("totalOwnership")),
        _ownership(player.get("cptOwnership")),
        _cell(player.get("cptSalary")),
        _cell(player.get("cptProjection")),
    ]


def _is_draftkings(player: object) -> bool:
    return isinstance(player, dict) and str(player.get("site", "")).strip().lower() in {"draftkings", "dk"}


def _showdown_players(html: str) -> list[dict]:
    pattern = r'\bPROJECTION_DATASET_\w+\s*=\s*JSON\.parse\(\s*("(?:\\.|[^"\\])*")\s*\)'
    matches = re.findall(pattern, html)
    if not matches:
        raise _MissingDraftKingsDataset("Missing DraftKings NFL Showdown dataset")
    players = []
    for raw in matches:
        rows = json.loads(json.loads(raw)).get("rows")
        if isinstance(rows, list):
            players += [row for row in rows if _is_draftkings(row)]
    if not players:
        raise ValueError("NFL Showdown dataset contains no DraftKings players")
    return players


def _showdown_dataset(players: list[dict]) -> tuple[list[dict], list[list[str]], int]:
    """Return DraftKings players and their worksheet rows, both in worksheet order, and the number of slates."""
    pairs = sorted(((_showdown_row(player), player) for player in players), key=lambda pair: pair[0])
    rows = [row for row, _ in pairs]
    return [player for _, player in pairs], rows, len({row[3] for row in rows})


def _dataset_rows(source: str, players: list[dict]) -> tuple[list[dict], list[list[str]], int]:
    if source == "Main":
        return players, [_player_row(player) for player in players], 1
    return _showdown_dataset(players)


def _publish_nfl(page: EtrPage, source: str, sheet: DfsSheetService, state: NflState, now: datetime) -> None:
    with _nfl_step("parse"):
        try:
            stamp, players = _main_dataset(page.text) if source == "Main" else (now, _showdown_players(page.text))
        except Exception as exc:
            if not handle_unparsed_page(page, source, missing_dataset=isinstance(exc, _MissingDraftKingsDataset)):
                raise
            return
        # Row errors on a dataset that did parse are not an unpublished page; they raise as before.
        players, rows, slates = _dataset_rows(source, players)
    logger.info("ETR NFL %s fetched players=%d slates=%d", source, len(rows), slates)
    with _nfl_step("sheet publication"), state.publication_lock():
        _publish_rows(sheet, state, source, players, rows, stamp)


def _publish_rows(
    sheet: DfsSheetService, state: NflState, source: str, players: list[dict], rows: list[list[str]], stamp: datetime
) -> None:
    """Write the worksheet, then save the parsed rows; Main's time is ETR's, Showdown's is when it was fetched."""
    written = _write_if_newer(sheet, stamp, rows) if source == "Main" else _write_if_changed(sheet, rows, stamp)
    new_slate = source == "Showdown" and written and _adds_a_slate(players)
    _save_nfl(state, source, stamp, players, written)
    if new_slate:
        state.record_new_slate(stamp.astimezone(_EASTERN).date())


def _adds_a_slate(players: list[dict]) -> bool:
    """Whether these Showdown rows name a slate the saved rows do not. Call before saving them."""
    try:
        saved = load_nfl_rows(config.nfl_saved_path("Showdown"), "Showdown").players
    except NflSavedError:
        return True
    return bool({str(p.get("slate")) for p in players} - {str(p.get("slate")) for p in saved})


def _save_nfl(state: NflState, source: str, time: datetime, players: list[dict], written: bool) -> None:
    """Save the parsed rows after a worksheet write, or when none is saved yet; a skipped write keeps the file.

    A failed save is logged and stops nothing. The worksheet now holds this fetch, so the file left behind is
    stale and the next fetch would see nothing newer; it is removed so that fetch saves again.
    """
    path = config.nfl_saved_path(source)
    if not (written or not path.exists()):
        return
    try:
        save_nfl_rows(path, source, time, players, state.write_saved)
    except Exception:
        logger.exception("NFL_SAVE_FAILED source=%s path=%s", source, path)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("NFL_SAVED_REMOVE_FAILED source=%s path=%s", source, path)


def _write_if_changed(sheet: DfsSheetService, rows: list[list[str]], now: datetime) -> bool:
    tab = SheetNames.ETR_NFL_SHOWDOWN
    digest = hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()
    with _nfl_step("sheet read"):
        current = sheet.get_values_from_range("A1:D1", sheet_name=tab)
        if current and len(current[0]) > 3 and current[0][3] == digest:
            logger.info("ETR NFL Showdown update skipped: unchanged content hash")
            return False
    with _nfl_step("sheet write"):
        sheet.clear_sheet_range(SheetRanges.ETR_NFL_PROJECTIONS_BODY, sheet_name=tab)
        sheet.write_values_to_sheet_range(
            [_SHOWDOWN_HEADERS, *rows], SheetRanges.ETR_NFL_PROJECTIONS_START, sheet_name=tab
        )
        fetched = now.astimezone(UTC).isoformat()
        sheet.write_values_to_sheet_range(
            [["Fetched At (UTC)", fetched, "Content Hash", digest]], "A1:D1", sheet_name=tab
        )
    logger.info("ETR NFL Showdown published to worksheet %s", tab)
    return True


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


def _write_if_newer(sheet: DfsSheetService, stamp: datetime, rows: list[list[str]]) -> bool:
    tab = SheetNames.ETR_NFL_PROJECTIONS
    with _nfl_step("sheet read"):
        current = sheet.get_values_from_range("A1:B1", sheet_name=tab)
        prior = _stored_stamp(current[0][1]) if current and len(current[0]) > 1 else None
        if prior is not None and stamp <= prior:
            logger.info("ETR NFL Main update skipped: no newer provider timestamp")
            return False
    with _nfl_step("sheet write"):
        sheet.clear_sheet_range(SheetRanges.ETR_NFL_PROJECTIONS_BODY, sheet_name=tab)
        sheet.write_values_to_sheet_range([_HEADERS, *rows], SheetRanges.ETR_NFL_PROJECTIONS_START, sheet_name=tab)
        sheet.write_values_to_sheet_range([["Last Updated", stamp.isoformat()]], "A1:B1", sheet_name=tab)
    logger.info("ETR NFL Main published to worksheet %s", tab)
    return True


@contextmanager
def _nfl_step(stage: str):
    try:
        yield
    except Exception as exc:
        exc.add_note(f"ETR NFL step failed: {stage}")
        raise


def _due_source(eastern: datetime, state: NflState) -> tuple[str, str] | None:
    """The scheduled source, unless today's new Showdown slate is saved and only the late refresh remains."""
    scheduled = _scheduled_source(eastern)
    early_showdown = scheduled is not None and scheduled[0] == "Showdown" and eastern.time() < _LATE_SHOWDOWN
    if early_showdown and state.new_slate_saved(eastern.date()):
        logger.info("ETR NFL Showdown fetch skipped: a new slate was saved today; next is the late refresh")
        return None
    return scheduled


def publish_nfl_projections(services: Services, now: datetime, *, state: NflState | None = None) -> None:
    eastern = now.astimezone(_EASTERN)
    if not is_nfl_season(eastern):
        logger.info("ETR NFL fetch skipped: off-season")
        return
    state = state or NflState(config.etr_cooldown_path(), browser_login.LOCK_PATH)
    scheduled = _due_source(eastern, state)
    if scheduled is None:
        return
    source, window = scheduled
    lock = state.attempt_lock()
    if lock is None:
        logger.info("ETR NFL fetch skipped: another NFL attempt is in flight")
        return
    with lock:
        page = _fetch_window(services, window, state, source)
    if page is not None:
        _publish_nfl(page, source, services.sheet, state, now)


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


def _fetch_window(services: Services, window: str, state: NflState, source: str) -> EtrPage | None:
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
    return _request_page(services, etr, source)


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


def _request_page(services: Services, etr: EtrService, source: str) -> EtrPage | None:
    with _nfl_step("transport"):
        logger.info("ETR NFL %s fetch started", source)
        response = etr.get(_MAIN_URL if source == "Main" else _SHOWDOWN_URL)
        if _record_terminal(services, etr):
            return None
        response.raise_for_status()
        return EtrPage(response.text, response.status_code, str(response.url))
