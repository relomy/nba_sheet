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
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from nba_sheet import config
from nba_sheet.services.etr_cooldown import LOGIN_FAILED
from nba_sheet.services.etr_nfl_mini import MINI_URL, MINI_WINDOWS, MissingMiniDataset, mini_dataset
from nba_sheet.services.etr_nfl_page import EtrPage, handle_unparsed_page
from nba_sheet.services.etr_nfl_stamp import stored_stamp
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory
from nba_sheet.services.implementations.etr_service import ETR_HTTP_ERRORS
from nba_sheet.services.nfl_saved import save_nfl_rows
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

if TYPE_CHECKING:
    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.implementations.etr_service import EtrService
    from nba_sheet.services.pipeline_types import Services

_EASTERN = ZoneInfo("America/New_York")
_LATE_AFTER = timedelta(minutes=5)  # one pipeline run; a fetch starting this long after its window is late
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
_TERMINAL = {EtrPageCategory.ACCOUNT_BLOCKED, EtrPageCategory.RATE_LIMITED, EtrPageCategory.LOCKED_OUT}
logger = logging.getLogger(__name__)


def is_nfl_season(eastern: datetime) -> bool:
    """September through February 15 in Eastern time."""
    return eastern.month >= 9 or eastern.month == 1 or (eastern.month == 2 and eastern.day <= 15)


def _latest_window(eastern: datetime) -> tuple[str, datetime, datetime] | None:
    """Source, start and close of today's latest window to have started. Main wins a shared start time."""
    day = eastern.weekday()
    sources = (
        dict.fromkeys(_SHOWDOWN_WINDOWS[day], "Showdown")
        | dict.fromkeys(MINI_WINDOWS[day], "Mini")
        | dict.fromkeys(_MAIN_WINDOWS[day], "Main")
    )
    scheduled = max((start for start in sources if start <= eastern.time()), default=None)
    if scheduled is None:
        return None
    start = datetime.combine(eastern.date(), scheduled, _EASTERN)
    # An earlier window closes when the next starts, which makes that one the latest; a day bounds it here.
    duration = _LAST_WINDOW_DURATION if scheduled == max(sources) else timedelta(days=1)
    return sources[scheduled], start, start + duration


def _scheduled_source(eastern: datetime) -> tuple[str, str] | None:
    """The source and start of the open window."""
    latest = _latest_window(eastern)
    if latest is None or eastern >= latest[2]:
        return None
    return latest[0], latest[1].isoformat()


@dataclass(frozen=True)
class NflState:
    """NFL attempt storage and locks for browser exclusion and sheet publication."""

    cooldown_path: Path
    browser_lock_path: str
    write_saved: Callable[[str | Path, str], None] = atomic_write_text

    def _claim_path(self) -> Path:
        return self.cooldown_path.with_suffix(".nfl-window.txt")

    def window_claimed(self, window: str) -> bool:
        try:
            return self._claim_path().read_text(encoding="utf-8") >= window
        except FileNotFoundError:
            return False

    def claim_window(self, window: str) -> bool:
        """Save the attempt before contacting ETR while holding the NFL attempt lock."""
        if self.window_claimed(window):
            return False
        path = self._claim_path()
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


def _publish_mini(page: EtrPage, state: NflState) -> None:
    """Save the lists' rows for the dashboard; the Google Sheet has no Mini worksheet."""
    with _nfl_step("parse"):
        try:
            stamp, players = mini_dataset(page.text)
        except Exception as exc:
            if not handle_unparsed_page(page, "Mini", missing_dataset=isinstance(exc, MissingMiniDataset)):
                raise
            return
    logger.info("ETR NFL Mini fetched players=%d slates=%d", len(players), len({p["slate"] for p in players}))
    with _nfl_step("save"), state.publication_lock():
        _save_nfl(state, "Mini", stamp, players, True)


def _publish_nfl(page: EtrPage, source: str, sheet: DfsSheetService, state: NflState, now: datetime) -> None:
    if source == "Mini":
        return _publish_mini(page, state)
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
    _save_nfl(state, source, stamp, players, written)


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


def _write_if_newer(sheet: DfsSheetService, stamp: datetime, rows: list[list[str]]) -> bool:
    tab = SheetNames.ETR_NFL_PROJECTIONS
    with _nfl_step("sheet read"):
        current = sheet.get_values_from_range("A1:B1", sheet_name=tab)
        prior = stored_stamp(current[0][1]) if current and len(current[0]) > 1 else None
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


def publish_nfl_projections(services: Services, now: datetime, *, state: NflState | None = None) -> None:
    eastern = now.astimezone(_EASTERN)
    if not is_nfl_season(eastern):
        logger.info("ETR NFL fetch skipped: off-season")
        return
    scheduled = _scheduled_source(eastern)
    if scheduled is None:
        return
    source, window = scheduled
    state = state or NflState(config.etr_cooldown_path(), browser_login.LOCK_PATH)
    page = _attempt_window(services, window, state, source, now)
    if page is not None:
        _publish_nfl(page, source, services.sheet, state, now)


def _attempt_window(services: Services, window: str, state: NflState, source: str, now: datetime) -> EtrPage | None:
    if state.window_claimed(window):  # silent: every later run of an open window lands here
        return None
    lock = state.attempt_lock()
    if lock is None:
        logger.info("ETR NFL fetch skipped: another NFL attempt is in flight")
        return None
    with lock:
        return _fetch_window(services, window, state, source, now)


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


def _record_login_failure(services: Services) -> None:
    """Start the shared cooldown, unless no sign-in was made (a saved-session check failed, or the daily limit)."""
    if not services.etr_service.sign_in_counted:
        return
    if not services.etr_cooldown.record_outside_failure(LOGIN_FAILED):
        logger.warning("ETR NFL could not persist shared failure cooldown")


def _login_failed(etr: EtrService) -> bool:
    """Whether this run's login failed. NBA reaching its sign-in limit leaves NFL's share to try."""
    return etr.login_attempted and not etr.is_logged_in and not etr.sign_in_capped


def _log_if_late(source: str, window: str, now: datetime) -> None:
    late = now - datetime.fromisoformat(window)
    if late >= _LATE_AFTER:
        minutes = late // timedelta(minutes=1)
        logger.info("ETR NFL %s fetch running late: scheduled=%s minutes_late=%d", source, window, minutes)


def _fetch_window(services: Services, window: str, state: NflState, source: str, now: datetime) -> EtrPage | None:
    etr = services.etr_service
    if etr.terminal_failure is not None:
        logger.info("ETR NFL fetch skipped: terminal response")
        return None
    if _login_failed(etr):
        logger.info("ETR NFL fetch skipped: ETR authentication already failed")
        return None
    if not _admit_nfl_contact(services, state):
        return None
    if not state.claim_window(window):
        logger.info("ETR NFL fetch skipped: window already attempted")
        return None
    _log_if_late(source, window, now)
    if not _admit_nfl_contact(services, state):
        return None
    if not etr.is_logged_in and not _authenticate(services, state):
        return None
    return _request_page(services, etr, source)


def _authenticate(services: Services, state: NflState) -> bool:
    etr = services.etr_service
    etr.sign_in_sport = "nfl"
    with _nfl_step("authentication"):
        try:
            etr.login()
        except (*ETR_HTTP_ERRORS, OSError):
            _record_login_failure(services)
            raise
    if _record_terminal(services, etr):
        return False
    if not etr.is_logged_in:
        logger.warning("ETR NFL fetch skipped: ETR authentication failed")
        _record_login_failure(services)
        return False
    return _admit_nfl_contact(services, state)


def _request_page(services: Services, etr: EtrService, source: str) -> EtrPage | None:
    with _nfl_step("transport"):
        logger.info("ETR NFL %s fetch started", source)
        response = etr.get({"Main": _MAIN_URL, "Mini": MINI_URL}.get(source, _SHOWDOWN_URL))
        if _record_terminal(services, etr):
            return None
        response.raise_for_status()
        return EtrPage(response.text, response.status_code, str(response.url))
