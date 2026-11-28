from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict

from nba_sheet.services.types import Config, NotifyLineups

if TYPE_CHECKING:
    from dfs_common.discord import WebhookSender

    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.implementations.etr_service import EtrService
    from nba_sheet.services.implementations.flabs_service import FlabsService
    from nba_sheet.services.providers.models import ProviderFetchResult


class SetupData(TypedDict):
    config: Config
    sheet: DfsSheetService
    bot: WebhookSender
    send_notifications: bool
    lineup_notification_delta_threshold: float
    top_lineups_count: int
    must_have_min_appearances: int
    min_lineup_diff: int
    topn_structure_notification_enabled: bool
    topn_structure_notification_cooldown_minutes: int
    topn_structure_exposure_move_threshold: float
    topn_structure_stabilization_runs: int
    topn_structure_movers_count: int
    topn_structure_movers_hard_cap: int
    topn_structure_tier_max_names: int
    discord_components_v2: bool
    spreadsheet_id: str
    notify_lineups: NotifyLineups
    last_updated_etr: datetime | None
    last_updated_flabs: datetime | None
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    required_players_signature: str
    ignored_players_signature: str
    constraints_changed: bool
    flabs_service: FlabsService | None
    flabs_disabled: NotRequired[bool]
    etr_service: EtrService
    force_update: bool
    flabs_created_dt: NotRequired[datetime | None]
    flabs_changed: NotRequired[bool]
    last_updated_on_etr: NotRequired[datetime]
    etr_changed: NotRequired[bool]
    etr_response: NotRequired[Any]
    etr_projections: NotRequired[ProviderFetchResult | None]
    metadata: NotRequired[dict[str, Any]]


class ConstraintState(TypedDict):
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    required_players_signature: str
    ignored_players_signature: str
    constraints_changed: bool


__all__ = [
    "ConstraintState",
    "SetupData",
]
