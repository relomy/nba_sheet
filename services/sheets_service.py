"""Factory for building a SheetClient for this repo."""

import logging
from typing import Any

from dfs_common.sheets import SheetClient, service_account_provider

DEFAULT_SPREADSHEET_ID = "18F1MiKpVvUXiywjn8NL2dpPkBxDVGLW3CFL0QdLq-0w"


def make_sheet_client(
    spreadsheet_id: str | None = None,
    *,
    service: Any | None = None,
    credentials_provider: Any | None = None,
    logger: logging.Logger | None = None,
) -> SheetClient:
    resolved_spreadsheet_id = spreadsheet_id or DEFAULT_SPREADSHEET_ID
    if credentials_provider is None and service is None:
        credentials_provider = service_account_provider("client_secret.json")
    return SheetClient(
        spreadsheet_id=resolved_spreadsheet_id,
        service=service,
        credentials_provider=credentials_provider,
        logger=logger,
    )
