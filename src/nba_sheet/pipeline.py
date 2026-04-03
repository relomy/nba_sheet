from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable, NamedTuple, Protocol

from dfs_common.discord import WebhookSender

from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.types import (
    EtrFetchResult,
    EtrTopNAnalysis,
    FlabsFetchResult,
    NotifyLineups,
    OptimalLineups,
    ProjectionTable,
    ScheduleResult,
    SheetValues,
    TeamMatchups,
    TeamTipoffs,
)


def _empty_projection_table() -> ProjectionTable:
    return {}


class HandleNotificationsAndChanges(Protocol):
    def __call__(
        self,
        optimal_lineups: OptimalLineups,
        bot: WebhookSender,
        required_players: list[str],
        ignored_players: list[str],
        constraint_conflicts: list[str],
        etr_data_available: bool,
        combined_dict: ProjectionTable,
        notify_lineups: NotifyLineups,
        send_notifications: bool = False,
        etr_last_updated: datetime | None = None,
        flabs_last_updated: datetime | None = None,
        flabs_status: str = "available",
        lineup_notification_delta_threshold: float = 0.0,
        *,
        etr_topn_analysis: EtrTopNAnalysis | None = None,
        topn_structure_notification_enabled: bool = True,
        topn_structure_notification_cooldown_minutes: int = 15,
        topn_structure_exposure_move_threshold: float = 20.0,
        topn_structure_stabilization_runs: int = 2,
        topn_structure_movers_count: int = 5,
        topn_structure_movers_hard_cap: int = 7,
        topn_structure_tier_max_names: int = 8,
    ) -> None: ...


class PipelineDeps(NamedTuple):
    """Callable bundle used to assemble pipeline behavior."""

    setup_services_and_config: Callable[[bool], SetupData]
    check_update_conditions: Callable[[SetupData], bool]
    fetch_etr_data: Callable[[SetupData], EtrFetchResult]
    fetch_flabs_data: Callable[[SetupData], FlabsFetchResult]
    get_schedule_data: Callable[[SetupData], ScheduleResult]
    enrich_with_schedule: Callable[[ProjectionTable, ProjectionTable, TeamTipoffs, TeamMatchups], None]
    write_etr_sheet: Callable[[DfsSheetService, ProjectionTable, bool, bool, bool], None]
    process_flabs_projections: Callable[
        [
            ProjectionTable,
            ProjectionTable,
            ProjectionTable,
            bool,
            TeamTipoffs,
            TeamMatchups,
        ],
        ProjectionTable,
    ]
    write_flabs_sheet: Callable[[DfsSheetService, ProjectionTable], None]
    create_combined_projections: Callable[[ProjectionTable, ProjectionTable], tuple[SheetValues, ProjectionTable]]
    write_combined_sheet: Callable[[DfsSheetService, SheetValues], None]
    optimize_lineups: Callable[
        [
            ProjectionTable,
            ProjectionTable,
            ProjectionTable,
            bool,
            SetupData,
            TeamTipoffs,
            TeamMatchups,
        ],
        tuple[OptimalLineups, EtrTopNAnalysis | None],
    ]
    handle_notifications_and_changes: HandleNotificationsAndChanges
    write_final_outputs: FinalOutputsWriter
    write_last_updated: Callable[[str, datetime | None, datetime | None, str | None, str | None], None]


def run_pipeline(deps: PipelineDeps, force_update: bool, last_updated_file: str) -> None:
    """Run the lineup pipeline once using the provided dependency callables."""
    logger = logging.getLogger(__name__)
    setup_data: SetupData = deps.setup_services_and_config(force_update)
    if not setup_data:
        return

    if not deps.check_update_conditions(setup_data):
        return

    data_dict, etr_all_dict, etr_data_available, last_updated_on_etr = deps.fetch_etr_data(setup_data)
    flabs_dict, flabs_created_dt = deps.fetch_flabs_data(setup_data)

    team_tipoffs, team_matchups = deps.get_schedule_data(setup_data)
    deps.enrich_with_schedule(data_dict, flabs_dict, team_tipoffs, team_matchups)

    deps.write_etr_sheet(
        setup_data["sheet"],
        data_dict,
        setup_data["etr_changed"],
        force_update,
        setup_data["constraints_changed"],
    )

    flabs_available = bool(flabs_dict)
    if flabs_available:
        flabs_dict = deps.process_flabs_projections(
            flabs_dict,
            data_dict,
            etr_all_dict,
            etr_data_available,
            team_tipoffs,
            team_matchups,
        )
        deps.write_flabs_sheet(setup_data["sheet"], flabs_dict)
        flabs_available = bool(flabs_dict)
    else:
        logger.warning("Skipping FLabs projections and optimizer; no FLabs data.")

    combined_dict: ProjectionTable = _empty_projection_table()
    if etr_data_available and flabs_available:
        combined_values, combined_dict = deps.create_combined_projections(data_dict, flabs_dict)
        deps.write_combined_sheet(setup_data["sheet"], combined_values)
    else:
        logger.warning("Skipping combined projections because ETR or FLabs data is unavailable.")

    optimal_lineups, etr_topn_analysis = deps.optimize_lineups(
        data_dict,
        combined_dict,
        flabs_dict if flabs_available else _empty_projection_table(),
        etr_data_available,
        setup_data,
        team_tipoffs,
        team_matchups,
    )

    send_notifications = setup_data.get("send_notifications", True)
    lineup_notification_delta_threshold = setup_data.get("lineup_notification_delta_threshold", 0.0)
    notify_lineups: NotifyLineups = setup_data["notify_lineups"]
    if setup_data.get("flabs_disabled", False):
        flabs_status = "disabled"
    elif setup_data.get("flabs_service") is None:
        flabs_status = "unavailable"
    else:
        flabs_status = "available"
    try:
        topn_structure_notification_enabled = setup_data.get("topn_structure_notification_enabled", True)
        topn_structure_notification_cooldown_minutes = setup_data.get("topn_structure_notification_cooldown_minutes", 15)
        topn_structure_exposure_move_threshold = setup_data.get("topn_structure_exposure_move_threshold", 20.0)
        topn_structure_stabilization_runs = setup_data.get("topn_structure_stabilization_runs", 2)
        topn_structure_movers_count = setup_data.get("topn_structure_movers_count", 5)
        topn_structure_movers_hard_cap = setup_data.get("topn_structure_movers_hard_cap", 7)
        topn_structure_tier_max_names = setup_data.get("topn_structure_tier_max_names", 8)
        deps.handle_notifications_and_changes(
            optimal_lineups,
            setup_data["bot"],
            setup_data["required_players"],
            setup_data["ignored_players"],
            setup_data["constraint_conflicts"],
            etr_data_available,
            combined_dict,
            notify_lineups,
            send_notifications,
            last_updated_on_etr,
            flabs_created_dt,
            flabs_status,
            lineup_notification_delta_threshold,
            etr_topn_analysis=etr_topn_analysis,
            topn_structure_notification_enabled=topn_structure_notification_enabled,
            topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
            topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
            topn_structure_stabilization_runs=topn_structure_stabilization_runs,
            topn_structure_movers_count=topn_structure_movers_count,
            topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
            topn_structure_tier_max_names=topn_structure_tier_max_names,
        )
    except Exception:
        logger.exception(
            "NOTIFICATION_FAILURE send_notifications=%s notify_lineups=%s etr_available=%s last_updated_file=%s",
            send_notifications,
            list(notify_lineups.keys()),
            etr_data_available,
            last_updated_file,
        )
        raise

    deps.write_final_outputs(
        setup_data["sheet"],
        optimal_lineups,
        etr_topn_analysis=etr_topn_analysis,
        ignored_players=setup_data["sheet"].get_ignored_players(),
        required_players=setup_data["required_players"],
    )

    deps.write_last_updated(
        last_updated_file,
        last_updated_on_etr,
        flabs_created_dt,
        setup_data["required_players_signature"],
        setup_data["ignored_players_signature"],
    )
