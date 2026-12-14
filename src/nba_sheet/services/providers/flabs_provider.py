from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import requests

from nba_sheet.services.implementations.fantasylabs.flabs_csv_downloader import FlabsCSVDownloader
from nba_sheet.services.implementations.fantasylabs.flabs_parser import FlabsParser
from nba_sheet.services.implementations.fantasylabs.flabs_projection_metadata_service import (
    FlabsProjectionMetadataService,
)
from nba_sheet.services.providers.models import ProviderFetchResult, ProviderUpdate

FLABS_CSV_CACHE = "flabs_projections.csv"


def _parse_flabs_created_date(value: str) -> datetime:
    return datetime.fromisoformat(value)


class FlabsProvider:
    def __init__(self, session: requests.Session, logger: logging.Logger | None = None) -> None:
        self._session = session
        self._logger = logger or logging.getLogger(__name__)

    def check_update(self, previous_updated_at: datetime | None, now: Callable[[], datetime]) -> ProviderUpdate:
        metadata_service = FlabsProjectionMetadataService(self._session, self._logger)
        metadata = metadata_service.fetch(now)
        updated_at = _parse_flabs_created_date(metadata["created_date"]).astimezone(UTC)
        created_date_source = str(metadata.get("created_date_source", ""))
        if created_date_source.startswith("fallback:"):
            changed = False
            if previous_updated_at is not None:
                updated_at = previous_updated_at
        else:
            changed = previous_updated_at is None or updated_at > previous_updated_at
        return ProviderUpdate(changed=changed, updated_at=updated_at, metadata=metadata)

    def fetch(
        self,
        metadata: dict[str, Any],
        save_to: str | None = FLABS_CSV_CACHE,
        csv_bytes: bytes | None = None,
    ) -> ProviderFetchResult:
        data = csv_bytes
        if data is None:
            downloader = FlabsCSVDownloader(self._session, self._logger)
            data = downloader.download(metadata, save_to=save_to)
        if not data:
            return ProviderFetchResult(records={}, available=False)

        parser = FlabsParser(self._logger)
        rows = parser.read_csv_bytes(data)
        parsed = parser.parse(rows)
        return ProviderFetchResult(records=parsed, available=bool(parsed))
