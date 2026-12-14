"""Factory for building a SheetClient for this repo."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

from dfs_common.sheets import SheetClient, service_account_provider

from nba_sheet import config as app_config
from nba_sheet.services.dfs_sheet_repository import DfsSheetRepository
from nba_sheet.services.dfs_sheet_service import DfsSheetService

# Retries for transient Sheets API errors (5xx, 429); backoff waits at most 62 s.
SHEETS_NUM_RETRIES = 5


def make_sheet_client(
    spreadsheet_id: str | None = None,
    *,
    session: Any | None = None,
    credentials_provider: Any | None = None,
    logger: logging.Logger | None = None,
) -> SheetClient:
    if not spreadsheet_id:
        raise ValueError("spreadsheet_id is required; set SPREADSHEET_ID or spreadsheet_id in config.json")
    if credentials_provider is None and session is None:
        credentials_provider = service_account_provider(str(app_config.service_account_path()))
    return SheetClient(
        spreadsheet_id=spreadsheet_id,
        session=session,
        credentials_provider=credentials_provider,
        logger=logger,
        num_retries=SHEETS_NUM_RETRIES,
    )


def build_dfs_sheet_service(
    *,
    now: Callable[[], datetime],
    spreadsheet_id: str | None = None,
    session: Any | None = None,
    credentials_provider: Any | None = None,
    logger: logging.Logger | None = None,
) -> DfsSheetService:
    client = make_sheet_client(
        spreadsheet_id=spreadsheet_id,
        session=session,
        credentials_provider=credentials_provider,
        logger=logger,
    )
    repo = DfsSheetRepository(client)
    return DfsSheetService(repo, now)
