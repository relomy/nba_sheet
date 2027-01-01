from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, TypedDict

from nba_sheet.services.etr_cooldown import CooldownDecision
from nba_sheet.services.etr_outcome import LastEtrCheck
from nba_sheet.services.notification_settings import NotificationSettings

if TYPE_CHECKING:
    from dfs_common.discord import WebhookSender

    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.etr_cooldown import EtrCooldown
    from nba_sheet.services.etr_status import EtrStatus
    from nba_sheet.services.implementations.etr_service import EtrService
    from nba_sheet.services.implementations.flabs_service import FlabsService
    from nba_sheet.services.providers.models import ProviderFetchResult


@dataclass(frozen=True)
class RunConfig:
    """Resolved settings and constraint state for one run."""

    notification_settings: NotificationSettings
    top_lineups_count: int
    must_have_min_appearances: int
    min_lineup_diff: int
    last_updated_etr: datetime | None
    last_updated_flabs: datetime | None
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    required_players_signature: str
    ignored_players_signature: str
    constraints_changed: bool
    force_update: bool
    etr_constraints_pending: bool = False  # no ETR lineup has been solved with these constraints yet
    etr_constraints_unsolved: bool = False  # the last ETR solve with them found no lineup

    @property
    def etr_lineup_owed(self) -> bool:
        """Whether the locked and ignored players changed, or still wait for their ETR lineup."""
        return self.constraints_changed or self.etr_constraints_pending


@dataclass(frozen=True)
class Services:
    """Live services for one run."""

    sheet: DfsSheetService
    bot: WebhookSender
    flabs_service: FlabsService | None
    flabs_disabled: bool
    etr_service: EtrService
    etr_cooldown: EtrCooldown
    etr_decision: CooldownDecision
    etr_status: EtrStatus


@dataclass(frozen=True)
class PipelineSetup:
    config: RunConfig
    services: Services


@dataclass(frozen=True)
class UpdateCheck:
    """Outcome of checking ETR and FLabs for updates."""

    flabs_created_dt: datetime | None
    flabs_changed: bool
    last_updated_on_etr: datetime
    etr_updated_at_is_fallback: bool
    etr_changed: bool
    etr_projections: ProviderFetchResult | None
    metadata: dict[str, Any]
    etr_check: LastEtrCheck | None = None
    etr_slate_open: bool = True
    """ETR's table is today's and the last game has not started, so a player change may be solved from it."""


class ConstraintState(TypedDict):
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    required_players_signature: str
    ignored_players_signature: str
    constraints_changed: bool


__all__ = [
    "ConstraintState",
    "PipelineSetup",
    "RunConfig",
    "Services",
    "UpdateCheck",
]
