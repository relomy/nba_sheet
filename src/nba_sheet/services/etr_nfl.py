"""ETR's DraftKings NFL projections, fetched in the NBA browser session and written to their own sheet tab.

Best-effort: every failure is logged with its step and swallowed, so NFL never affects the NBA run.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.implementations.etr.parser import EtrParser
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

ETR_NFL_PROJECTIONS_URL = "https://establishtherun.com/draftkings-nfl-projections/"
_SEASON_START_MONTH = 9
_SEASON_END_MONTH, _SEASON_END_DAY = 2, 15  # Super Bowl weekend


def is_nfl_season(now: datetime) -> bool:
    """September through mid-February."""
    if now.month >= _SEASON_START_MONTH or now.month == 1:
        return True
    return now.month == _SEASON_END_MONTH and now.day <= _SEASON_END_DAY


def _log_failure(logger: logging.Logger, step: str, detail: str) -> None:
    logger.warning("ETR NFL fetch failed: step=%s %s", step, detail)


def _write(sheet: DfsSheetService, rows: list[list[str]], now: datetime) -> None:
    sheet.clear_sheet_range(SheetRanges.ETR_NFL_PROJECTIONS_BODY, sheet_name=SheetNames.ETR_NFL_PROJECTIONS)
    sheet.write_values_to_sheet_range(
        rows, SheetRanges.ETR_NFL_PROJECTIONS_START, sheet_name=SheetNames.ETR_NFL_PROJECTIONS
    )
    sheet.add_last_updated_timestamp(sheet_name=SheetNames.ETR_NFL_PROJECTIONS)


def publish_nfl_projections(sheet: DfsSheetService, check: Any, now: datetime) -> None:
    """Parse the NFL page captured during the NBA fetch and write it to its tab; never raises."""
    logger = logging.getLogger(__name__)
    if not is_nfl_season(now):
        logger.info("ETR NFL fetch skipped: off-season.")
        return
    html = getattr(check, "nfl_html", None)
    if html is None:
        _log_failure(logger, "download", f"category={getattr(check, 'nfl_failure', None) or 'not_fetched'}")
        return
    try:
        rows = EtrParser().parse_etr_data(html, filter_slates=False)
    except Exception as exc:  # noqa: BLE001 - NFL is best-effort; any failure is logged, never raised
        _log_failure(logger, "parse", f"exception={type(exc).__name__}")
        return
    if len(rows) < 2:
        _log_failure(logger, "parse", "category=no_rows")
        return
    try:
        _write(sheet, rows, now)
    except Exception as exc:  # noqa: BLE001 - NFL is best-effort; any failure is logged, never raised
        _log_failure(logger, "write", f"exception={type(exc).__name__}")
