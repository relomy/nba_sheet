"""Publish ETR's DraftKings NFL CSVs during the scheduled Eastern-time windows."""

from __future__ import annotations

import csv
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError

from nba_sheet import config
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import ERROR_CATEGORY, EtrPageCategory, classify_etr_page
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

if TYPE_CHECKING:
    from playwright.sync_api import Page

    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.pipeline_types import Services

_EASTERN = ZoneInfo("America/New_York")
_WINDOW_MINUTES = 5
# Playwright's has_text concatenates adjacent nodes without word boundaries.
_TIMESTAMP = re.compile(
    r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s+[A-Z][a-z]{2}\s+\d{1,2},\s+\d{4}\s+"
    r"\d{1,2}:\d{2}\s*[AP]M\s+E[DS]T"
)


@dataclass(frozen=True)
class NflSource:
    slug: str
    title: str
    tab: str
    windows: tuple[tuple[int, ...], ...]
    csv_headers: str
    output_headers: str
    input_columns: str


MAIN = NflSource(
    "draftkings-fanduel-yahoo-projections",
    "DraftKings NFL DFS Projections - Main Slate",
    SheetNames.ETR_NFL_PROJECTIONS,
    ((), (1000,), (1000,), (1000,), (1000,), (1000, 1200, 1500), (800, 900, 1200, 1245, 1545)),
    "Player,DK Pos,Team,Opp,DK Salary,DK Proj,DK Value,Small Field,Large Field,DK Floor,DK Ceiling,id",
    "Player,Pos,Team,Opp,Salary,DK Proj,PTS/$1k,Floor,Ceiling,Small Own%,Large Own%",
    "Player,DK Pos,Team,Opp,DK Salary,DK Proj,,DK Floor,DK Ceiling,Small Field,Large Field",
)
SHOWDOWN = NflSource(
    "draftkings-showdown-and-fanduel-single-game-projections",
    "NFL Showdown Projections",
    SheetNames.ETR_NFL_SHOWDOWN,
    ((1000, 1900, 2000), (), (), (1900, 2000), (), (1900,), (1900, 2000)),
    "Player,Pos,Team,Salary,Proj,Ceiling,Total Own,CPT Own,CPT Salary,CPT Proj,Site,Slate",
    "Player,Pos,Team,Slate,Salary,DK Proj,PTS/$1k,Ceiling,Total Own%,CPT Own%,CPT Salary,CPT Proj",
    "Player,Pos,Team,Slate,Salary,Proj,,Ceiling,Total Own,CPT Own,CPT Salary,CPT Proj",
)
SOURCES = (MAIN, SHOWDOWN)
logger = logging.getLogger(__name__)


def is_nfl_season(eastern: datetime) -> bool:
    """September through February 15 in Eastern time."""
    return eastern.month >= 9 or eastern.month == 1 or (eastern.month == 2 and eastern.day <= 15)


def nfl_window(now: datetime, source: NflSource) -> str | None:
    eastern = now.astimezone(_EASTERN)
    if not is_nfl_season(eastern):
        return None
    for scheduled in source.windows[eastern.weekday()]:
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


def _sheet_cell(label: str, value: str, row: dict[str, str]) -> str:
    if label == "PTS/$1k":
        salary = row.get("DK Salary", row.get("Salary", "")).strip().removeprefix("$").replace(",", "")
        projection = row.get("DK Proj", row.get("Proj", "")).strip()
        if not salary or not projection or float(salary) == 0:
            return ""
        return f"{float(projection) * 1000 / float(salary):.2f}"
    if label.endswith("%") and value.strip():
        return value.strip().removesuffix("%") + "%"
    return value


def _read_players(stream: Iterable[str], source: NflSource) -> list[dict[str, str]]:
    rows = [row for row in csv.reader(stream, strict=True) if any(row)]
    if not rows or rows[0] != source.csv_headers.split(","):
        raise ValueError("Unexpected NFL projections CSV headers")
    if any(len(row) != len(rows[0]) or not row[0].strip() for row in rows[1:]):
        raise ValueError("Incomplete NFL projections CSV player rows")
    return [dict(zip(rows[0], row, strict=True)) for row in rows[1:]]


def transform_nfl_csv(stream: Iterable[str], source: NflSource) -> list[list[str]]:
    """Read an ETR CSV and return the destination header and DraftKings rows."""
    players = _read_players(stream, source)
    dk_players = [row for row in players if row.get("Site", "DK").strip().casefold() in {"dk", "draftkings"}]
    if not dk_players:
        raise ValueError("NFL projections CSV contains no DraftKings players")
    headers = source.output_headers.split(",")
    columns = list(zip(headers, source.input_columns.split(","), strict=True))
    return [headers, *[[_sheet_cell(label, row.get(key, ""), row) for label, key in columns] for row in dk_players]]


def _publish_page(page: Page, sheet: DfsSheetService, source: NflSource) -> None:
    page.goto(f"https://establishtherun.com/{source.slug}/", wait_until="domcontentloaded")
    if classify_etr_page(page.content()) is EtrPageCategory.ACCOUNT_BLOCKED:
        raise browser_login.EtrAccountBlockedError(f"ETR account blocked on {source.title}")

    title = page.get_by_text(source.title, exact=True)
    section = title.locator('xpath=ancestor::*[.//*[normalize-space(.)="Download CSV"]][1]')
    match = _TIMESTAMP.search(section.filter(has_text=_TIMESTAMP).inner_text(timeout=15_000))
    if match is None:
        raise ValueError(f"Missing ETR timestamp for {source.title}")
    stamp = " ".join(match[0].split())
    tab = source.tab
    current = sheet.get_values_from_range("A1:B1", sheet_name=tab)
    headers = [source.output_headers.split(",")]
    if current and current[0][1:2] == [stamp] and sheet.get_values_from_range("A3:Z3", sheet_name=tab) == headers:
        return
    with page.expect_download() as pending:
        section.get_by_text("Download CSV", exact=True).click()
    with pending.value.path().open(encoding="utf-8-sig", newline="") as stream:
        rows = transform_nfl_csv(stream, source)
    sheet.clear_sheet_range(SheetRanges.ETR_NFL_PROJECTIONS_BODY, sheet_name=tab)
    sheet.write_values_to_sheet_range(rows, SheetRanges.ETR_NFL_PROJECTIONS_START, sheet_name=tab)
    sheet.write_values_to_sheet_range([["Last Updated", stamp]], "A1:B1", sheet_name=tab)


def publish_nfl_projections(services: Services, now: datetime) -> None:
    if not is_nfl_season(now.astimezone(_EASTERN)):
        logger.info("ETR NFL fetch skipped: off-season")
        return
    for source in SOURCES:
        window = nfl_window(now, source)
        if window is not None:
            _publish_window(services, source, window)
            return


def _publish_window(services: Services, source: NflSource, window: str) -> None:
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
                _publish_page(page, services.sheet, source)
        except (PlaywrightError, browser_login.BrowserLoginError) as exc:
            category = browser_login.browser_failure_category(exc)
            # Only a login or block concerns the shared account; an NFL page error must not hold or alert NBA.
            if category != ERROR_CATEGORY:
                services.etr_cooldown.record_independent_failure(category)
            logger.warning("ETR NFL browser failure: category=%s", category)
