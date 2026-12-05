from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from nba_sheet.services.types import ProjectionTable


@dataclass(frozen=True)
class ProviderUpdate:
    changed: bool
    updated_at: datetime | None
    metadata: dict[str, Any] = field(default_factory=dict)
    updated_at_is_fallback: bool = False


@dataclass(frozen=True)
class ProviderFetchResult:
    records: ProjectionTable
    records_all: ProjectionTable = field(default_factory=dict)
    available: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)
