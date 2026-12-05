from __future__ import annotations

import logging
from datetime import datetime
from typing import Callable, NamedTuple, Protocol

from dfs_common.discord import WebhookSender

from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs
from nba_sheet.services.browser_snapshot_writer import BrowserSnapshotWriter
from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.lineup_handler import NotificationStateStore
from nba_sheet.services.metrics import ETR
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.topn_structure_notification_state import TopNNotificationStateStore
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
        state_store: NotificationStateStore,
        topn_state_store: TopNNotificationStateStore,
        clock: Callable[[], datetime],
        etr_dict: ProjectionTable,
        flabs_dict: ProjectionTable,
        combined_all_dict: ProjectionTable,
        etr_topn_analysis: EtrTopNAnalysis | None = None,
        topn_structure_notification_enabled: bool = True,
        topn_structure_notification_cooldown_minutes: int = 15,
        topn_structure_exposure_move_threshold: float = 20.0,
        topn_structure_stabilization_runs: int = 2,
        topn_structure_movers_count: int = 5,
        topn_structure_movers_hard_cap: int = 7,
        topn_structure_tier_max_names: int = 8,
        discord_components_v2: bool = False,
        spreadsheet_id: str = "",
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
        tuple[ProjectionTable, ProjectionTable],
    ]
    write_flabs_sheet: Callable[[DfsSheetService, ProjectionTable], None]
    create_combined_projections: Callable[
        [ProjectionTable, ProjectionTable], tuple[SheetValues, ProjectionTable, ProjectionTable]
    ]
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
    write_browser_snapshot: BrowserSnapshotWriter
    notification_state_store: NotificationStateStore
    topn_notification_state_store: TopNNotificationStateStore
    clock: Callable[[], datetime]


def _etr_timestamp_to_save(etr_data_available: bool, fetched: datetime | None, previous: datetime | None):
    """Advance the ETR timestamp only when ETR rows were loaded.

    Otherwise the next run would see "no change" and skip ETR until the site publishes a newer timestamp.
    """
    return fetched if etr_data_available else previous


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

    flabs_all_dict = _empty_projection_table()
    flabs_available = bool(flabs_dict)
    if flabs_available:
        flabs_dict, flabs_all_dict = deps.process_flabs_projections(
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
    combined_all_dict: ProjectionTable = _empty_projection_table()
    if etr_data_available and flabs_available:
        combined_values, combined_dict, combined_all_dict = deps.create_combined_projections(data_dict, flabs_dict)
        deps.write_combined_sheet(setup_data["sheet"], combined_values)
    else:
        logger.warning("Skipping combined projections because ETR or FLabs data is unavailable.")

    lineup_flabs_dict = flabs_dict if flabs_available else _empty_projection_table()
    optimal_lineups, etr_topn_analysis = deps.optimize_lineups(
        data_dict,
        combined_dict,
        lineup_flabs_dict,
        etr_data_available,
        setup_data,
        team_tipoffs,
        team_matchups,
    )

    send_notifications = setup_data["send_notifications"]
    lineup_notification_delta_threshold = setup_data["lineup_notification_delta_threshold"]
    notify_lineups: NotifyLineups = setup_data["notify_lineups"]
    if setup_data.get("flabs_disabled", False):
        flabs_status = "disabled"
    elif setup_data.get("flabs_service") is None:
        flabs_status = "unavailable"
    else:
        flabs_status = "available"
    try:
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
            state_store=deps.notification_state_store,
            topn_state_store=deps.topn_notification_state_store,
            clock=deps.clock,
            etr_dict=data_dict,
            flabs_dict=flabs_all_dict,
            combined_all_dict=combined_all_dict,
            etr_topn_analysis=etr_topn_analysis,
            topn_structure_notification_enabled=setup_data["topn_structure_notification_enabled"],
            topn_structure_notification_cooldown_minutes=setup_data["topn_structure_notification_cooldown_minutes"],
            topn_structure_exposure_move_threshold=setup_data["topn_structure_exposure_move_threshold"],
            topn_structure_stabilization_runs=setup_data["topn_structure_stabilization_runs"],
            topn_structure_movers_count=setup_data["topn_structure_movers_count"],
            topn_structure_movers_hard_cap=setup_data["topn_structure_movers_hard_cap"],
            topn_structure_tier_max_names=setup_data["topn_structure_tier_max_names"],
            discord_components_v2=setup_data["discord_components_v2"],
            spreadsheet_id=setup_data["spreadsheet_id"],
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
        _etr_timestamp_to_save(etr_data_available, last_updated_on_etr, setup_data.get("last_updated_etr")),
        flabs_created_dt,
        setup_data["required_players_signature"],
        setup_data["ignored_players_signature"],
    )

    _write_browser_snapshot(deps, data_dict, optimal_lineups, last_updated_on_etr, team_tipoffs)


def _write_browser_snapshot(
    deps: PipelineDeps,
    etr_table: ProjectionTable,
    optimal_lineups: OptimalLineups,
    etr_updated_at: datetime | None,
    team_tipoffs: TeamTipoffs,
) -> None:
    """Best-effort: the snapshot is an experimental local output that nothing downstream relies on."""
    try:
        deps.write_browser_snapshot(
            BrowserSnapshotInputs(etr_table, optimal_lineups.get(ETR.key), etr_updated_at, team_tipoffs, deps.clock)
        )
    except Exception:
        logging.getLogger(__name__).exception("BROWSER_SNAPSHOT_FAILED")
