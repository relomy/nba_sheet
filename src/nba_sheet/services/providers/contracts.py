from __future__ import annotations

from datetime import datetime
from typing import Protocol

from nba_sheet.services.providers.models import ProviderFetchResult, ProviderUpdate


class ProjectionProvider(Protocol):
    def check_update(self, previous_updated_at: datetime | None) -> ProviderUpdate: ...

    def fetch(self, **kwargs: object) -> ProviderFetchResult: ...
