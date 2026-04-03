from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict

from nba_sheet.services.types import Config, NotifyLineups

if TYPE_CHECKING:
    from dfs_common.discord import WebhookSender

    from nba_sheet.services.dfs_sheet_service import DfsSheetService
    from nba_sheet.services.implementations.etr_service import EtrService
    from nba_sheet.services.implementations.flabs_service import FlabsService


class SetupData(TypedDict):
    config: Config
    sheet: DfsSheetService
    bot: WebhookSender
    send_notifications: NotRequired[bool]
    lineup_notification_delta_threshold: NotRequired[float]
    top_lineups_count: NotRequired[int]
    must_have_min_appearances: NotRequired[int]
    min_lineup_diff: NotRequired[int]
    topn_structure_notification_enabled: NotRequired[bool]
    topn_structure_notification_cooldown_minutes: NotRequired[int]
    topn_structure_exposure_move_threshold: NotRequired[float]
    topn_structure_stabilization_runs: NotRequired[int]
    topn_structure_movers_count: NotRequired[int]
    topn_structure_movers_hard_cap: NotRequired[int]
    topn_structure_tier_max_names: NotRequired[int]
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
