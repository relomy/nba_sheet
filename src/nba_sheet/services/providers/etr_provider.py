from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import cast

from nba_sheet.services.implementations.etr.browser_login import (
    LOCK_PATH,
    BrowserResponse,
    acquire_lock,
    fetch_projections_html,
)
from nba_sheet.services.implementations.etr.parser import EtrParser
from nba_sheet.services.implementations.etr.schema import Table
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.providers.models import ProviderFetchResult, ProviderUpdate
from nba_sheet.services.types import ProjectionTable

ETR_PROJECTIONS_URL = "https://establishtherun.com/draftkings-nba-projections/"


class EtrProvider:
    def __init__(self, etr_service: EtrService, logger: logging.Logger | None = None) -> None:
        self._etr_service = etr_service
        self._logger = logger or logging.getLogger(__name__)
        self._parser = EtrParser()

    def _fetch_html_with_browser(self) -> str | None:
        lock = acquire_lock(LOCK_PATH)
        if lock is None:
            self._logger.info("Another ETR browser login is running; skipping browser fallback.")
            return None
        try:
            return fetch_projections_html(
                self._etr_service.username,
                self._etr_service.password,
                ETR_PROJECTIONS_URL,
            )
        except Exception as exc:  # Playwright and login errors are both non-fatal here
            self._logger.warning("ETR browser login failed: %s", exc)
            return None
        finally:
            lock.close()

    def _fetch_response(self):
        if getattr(self._etr_service, "is_logged_in", True):
            return self._etr_service.get(ETR_PROJECTIONS_URL)
        self._logger.warning("ETR cookie login failed; trying browser login.")
        html = self._fetch_html_with_browser()
        return BrowserResponse(text=html) if html is not None else None

    def check_update(self, previous_updated_at: datetime | None) -> ProviderUpdate:
        response = self._fetch_response()
        if not response:
            status = getattr(response, "status_code", "unknown")
            self._logger.warning("Failed to retrieve ETR projections (status %s).", status)
            return ProviderUpdate(
                changed=False,
                updated_at=previous_updated_at,
                metadata={"response": response},
            )

        last_updated_on_etr = self._parser.parse_projections_last_updated(response.text)
        if not last_updated_on_etr:
            self._logger.warning("Could not determine ETR update time. Proceeding with update.")
            last_updated_on_etr = datetime.now(timezone.utc)
        changed = previous_updated_at is None or last_updated_on_etr > previous_updated_at
        return ProviderUpdate(
            changed=changed,
            updated_at=last_updated_on_etr,
            metadata={"response": response},
        )

    def fetch(self, html_content: str, include_all: bool = True) -> ProviderFetchResult:
        data_dict_all: ProjectionTable = {}
        all_rows: Table = self._parser.parse_etr_data(html_content, filter_slates=False)
        if all_rows:
            data_dict_all = cast(ProjectionTable, EtrParser.list_to_dict(all_rows))

        data_dict: ProjectionTable = {}
        main_rows: Table = self._parser.parse_etr_data(html_content, filter_slates=True)
        if main_rows:
            data_dict = cast(ProjectionTable, EtrParser.list_to_dict(main_rows))

        return ProviderFetchResult(
            records=data_dict,
            records_all=data_dict_all if include_all else {},
            available=bool(data_dict),
        )
