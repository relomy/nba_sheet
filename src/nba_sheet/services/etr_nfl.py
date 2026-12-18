"""Publish ETR's weekly NFL CSV during the scheduled Eastern-time windows."""

from __future__ import annotations

import csv
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError

from nba_sheet import config
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, classify_etr_page
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

if TYPE_CHECKING:
    from playwright.sync_api import Page

    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.pipeline_types import Services

ETR_NFL_PROJECTIONS_URL = "https://establishtherun.com/fantasy-point-projections/"
_EASTERN = ZoneInfo("America/New_York")
_WINDOWS = (
    (1000, 1900, 2000),  # Monday
    (1000,),
    (1000,),
    (1000, 1900, 2000),
    (1000,),
    (1000, 1200, 1500, 1900),
    (800, 900, 1200, 1245, 1545, 1900, 2000),
)
_WINDOW_MINUTES = 5
_TIMESTAMP = re.compile(
    r"\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+[A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}\s+"
    r"\d{1,2}:\d{2}\s*[AP]M\s+E[DS]T\b"
)
_DOWNLOAD = re.compile(r"download\s+csv", re.IGNORECASE)
_HEADERS = [
    "Player",
    "Pos",
    "Team",
    "Opp",
    "DK Proj",
    "FD Proj",
    "FFPC Proj",
    "Standard Proj",
    "Half PPR Proj",
    "Full PPR Proj",
    "DK Ceiling",
    "FD Ceiling",
    "Slate",
]
logger = logging.getLogger(__name__)


def is_nfl_season(eastern: datetime) -> bool:
    """September through February 15 in Eastern time."""
    return eastern.month >= 9 or eastern.month == 1 or (eastern.month == 2 and eastern.day <= 15)


def nfl_window(now: datetime) -> str | None:
    eastern = now.astimezone(_EASTERN)
    if not is_nfl_season(eastern):
        return None
    for scheduled in _WINDOWS[eastern.weekday()]:
        hour, minute = divmod(scheduled, 100)
        if hour == eastern.hour and minute <= eastern.minute < minute + _WINDOW_MINUTES:
            return eastern.replace(minute=minute, second=0, microsecond=0).isoformat()
    return None


def _claim_window(path: Path, window: str) -> bool:
    """Save the attempt before contacting ETR. Caller holds the shared browser lock."""
    try:
        previous = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        previous = ""
    if previous >= window:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(path, window)
    return True


def _download_rows(page: Page) -> list[list[str]]:
    with page.expect_download() as pending:
        page.get_by_text(_DOWNLOAD).click()
    with pending.value.path().open(encoding="utf-8-sig", newline="") as stream:
        rows = [row for row in csv.reader(stream, strict=True) if any(row)]
    if len(rows) < 2 or rows[0] != _HEADERS:
        raise ValueError("Unexpected NFL projections CSV headers or no players")
    if any(len(row) != len(rows[0]) or not row[0].strip() for row in rows[1:]):
        raise ValueError("Incomplete NFL projections CSV player rows")
    return rows


def _publish_page(page: Page, sheet: DfsSheetService) -> None:
    page.goto(ETR_NFL_PROJECTIONS_URL, wait_until="domcontentloaded")
    html = page.content()
    if classify_etr_page(html) is EtrPageCategory.ACCOUNT_BLOCKED:
        raise browser_login.EtrAccountBlockedError("ETR account blocked on NFL weekly projections")
    match = _TIMESTAMP.search(page.locator("body").inner_text())
    if match is None:
        category = classify_etr_page(html)
        logger.warning("ETR NFL timestamp missing: category=%s", category.value)
        return
    stamp = " ".join(match[0].split())
    tab = SheetNames.ETR_NFL_PROJECTIONS
    current = sheet.get_values_from_range("A1:B1", sheet_name=tab)
    if current and current[0][1:2] == [stamp]:
        return
    rows = _download_rows(page)
    sheet.clear_sheet_range(SheetRanges.ETR_NFL_PROJECTIONS_BODY, sheet_name=tab)
    sheet.write_values_to_sheet_range(rows, SheetRanges.ETR_NFL_PROJECTIONS_START, sheet_name=tab)
    sheet.write_values_to_sheet_range([["Last Updated", stamp]], "A1:B1", sheet_name=tab)


def publish_nfl_projections(services: Services, now: datetime) -> None:
    window = nfl_window(now)
    if window is None:
        return
    lock = browser_login.acquire_lock(browser_login.LOCK_PATH)
    if lock is None:
        return
    with lock:
        path = config.etr_cooldown_path().with_suffix(".nfl-window.txt")
        if not _claim_window(path, window) or services.etr_cooldown.contact_hold_active():
            return
        etr = services.etr_service
        try:
            with browser_login.authenticated_browser_page(etr.username, etr.password) as page:
                _publish_page(page, services.sheet)
        except (PlaywrightError, browser_login.BrowserLoginError) as exc:
            category = browser_login.browser_failure_category(exc)
            services.etr_cooldown.record_independent_failure(category)
            logger.warning("ETR NFL browser failure: category=%s", category)
