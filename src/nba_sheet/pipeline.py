from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import NamedTuple, Protocol

from dfs_common.discord import WebhookSender

from nba_sheet.clock import Now
from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.implementations.flabs_service import FlabsService
from nba_sheet.services.lineup_check import DayTipoffs, LineupCheck, no_day_tipoffs
from nba_sheet.services.lineup_handler import NotificationStateStore
from nba_sheet.services.metrics import ETR
from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.pipeline_types import PipelineSetup, RunConfig, Services, UpdateCheck
from nba_sheet.services.run_lock import RunLock
from nba_sheet.services.run_results import RunResults
from nba_sheet.services.topn_structure_notification_state import TopNNotificationStateStore
from nba_sheet.services.types import (
    EtrFetchResult,
    EtrTopNAnalysis,
    FlabsFetchResult,
    OptimalLineups,
    ProjectionTable,
    ScheduleResult,
    SheetValues,
    TeamMatchups,
    TeamTipoffs,
)

_NO_RUN_LOCK = RunLock()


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
        etr_last_updated: datetime | None = None,
        flabs_last_updated: datetime | None = None,
        flabs_status: str = "available",
        *,
        settings: NotificationSettings,
        state_store: NotificationStateStore,
        topn_state_store: TopNNotificationStateStore,
        now: datetime,
        etr_dict: ProjectionTable,
        flabs_dict: ProjectionTable,
        combined_all_dict: ProjectionTable,
        etr_topn_analysis: EtrTopNAnalysis | None = None,
        lineup_check: LineupCheck | None = None,
    ) -> None: ...


class FetchEtrData(Protocol):
    def __call__(
        self,
        check: UpdateCheck,
        etr_service: EtrService,
        *,
        force_update: bool,
        constraints_changed: bool,
        now: datetime,
    ) -> EtrFetchResult: ...


class FetchFlabsData(Protocol):
    def __call__(
        self, check: UpdateCheck, flabs_service: FlabsService | None, *, flabs_disabled: bool, force_update: bool
    ) -> FlabsFetchResult: ...


class WriteLastUpdated(Protocol):
    def __call__(
        self,
        file_path: str,
        etr_last_updated: datetime | None,
        flabs_last_updated: datetime | None,
        required_players_signature: str | None,
        ignored_players_signature: str | None,
        /,
        *,
        etr_lineup_solved: bool | None,
    ) -> None: ...


def _skip_nfl_projections(_services: Services, _now: datetime) -> None:
    return None


def _skip_upload_request() -> None:
    return None


def _skip_projection_copy(_results: RunResults, _config: RunConfig) -> None:
    return None


def _skip_nfl_status(_services: Services) -> None:
    return None


class PipelineDeps(NamedTuple):
    """Callable bundle used to assemble pipeline behavior."""

    setup_services_and_config: Callable[[bool], PipelineSetup]
    check_update_conditions: Callable[[RunConfig, Services, datetime], tuple[bool, UpdateCheck]]
    fetch_etr_data: FetchEtrData
    fetch_flabs_data: FetchFlabsData
    get_schedule_data: Callable[[datetime, datetime], ScheduleResult]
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
            RunConfig,
            TeamTipoffs,
            TeamMatchups,
        ],
        tuple[OptimalLineups, EtrTopNAnalysis | None],
    ]
    handle_notifications_and_changes: HandleNotificationsAndChanges
    write_final_outputs: FinalOutputsWriter
    write_last_updated: WriteLastUpdated
    save_run_results: Callable[[RunResults], None]
    notification_state_store: NotificationStateStore
    topn_notification_state_store: TopNNotificationStateStore
    clock: Now  # the entry point's clock; run_pipeline reads it once and passes the value down
    write_nfl_projections: Callable[[Services, datetime], None] = _skip_nfl_projections
    report_nfl_status: Callable[[Services], None] = _skip_nfl_status  # never raises, never contacts ETR
    request_upload: Callable[[], None] = _skip_upload_request  # starts the uploader in the background, never waits
    save_projection_copy: Callable[[RunResults, RunConfig], None] = _skip_projection_copy
    day_tipoffs: DayTipoffs = no_day_tipoffs  # for the Lineup check: today's tip-off per team, never from ETR
    run_lock: RunLock = _NO_RUN_LOCK  # keeps the check off the saved lineup while a run may change it


def _etr_timestamp_to_save(
    etr_data_available: bool,
    fetched: datetime | None,
    previous: datetime | None,
    updated_at_is_fallback: bool,
) -> datetime | None:
    """Advance the ETR timestamp only when ETR rows were loaded with a real update time.

    Otherwise the next run would see "no change" and skip ETR until the site publishes a newer timestamp.
    """
    return fetched if etr_data_available and not updated_at_is_fallback else previous


def _etr_lineup_solved(optimal_lineups: OptimalLineups, etr_data_available: bool) -> bool | None:
    """Whether the ETR solve found a lineup; ``None`` for a run with no ETR data, which solved none."""
    return ETR.key in optimal_lineups if etr_data_available else None


def _write_etr_sheet(
    deps: PipelineDeps, setup: PipelineSetup, check: UpdateCheck, data_dict: ProjectionTable, force_update: bool
) -> None:
    """A table from the cache is on the sheet already."""
    if check.etr_changed or check.etr_projections is not None:
        deps.write_etr_sheet(
            setup.services.sheet, data_dict, check.etr_changed, force_update, setup.config.constraints_changed
        )


def run_pipeline(deps: PipelineDeps, force_update: bool, last_updated_file: str) -> None:
    """Run the lineup pipeline once using the provided dependency callables."""
    logger = logging.getLogger(__name__)
    setup = deps.setup_services_and_config(force_update)
    config, services = setup.config, setup.services
    now = deps.clock()  # the run's start: every step below that needs the time takes this one value
    running = deps.run_lock.share()  # before the ETR check, until the notifications are done
    should_run, check = deps.check_update_conditions(config, services, now)
    lineup_check = _lineup_check(deps, config, services, check)
    if not should_run:
        _check_saved_lineup(deps, lineup_check)
        _write_nfl_projections(deps, services, now)
        _request_upload(deps)
        return
    # The NFL step runs after the solve, which can take long enough for its status entries to go overdue.
    deps.report_nfl_status(services)
    _request_upload(deps)  # the statuses are saved; the dashboard shows a new version is being worked on

    data_dict, etr_all_dict, etr_data_available, last_updated_on_etr = deps.fetch_etr_data(
        check,
        services.etr_service,
        force_update=config.force_update,
        constraints_changed=config.etr_lineup_owed,
        now=now,
    )
    flabs_dict, flabs_created_dt = deps.fetch_flabs_data(
        check,
        services.flabs_service,
        flabs_disabled=services.flabs_disabled,
        force_update=config.force_update,
    )

    team_tipoffs, team_matchups = deps.get_schedule_data(check.last_updated_on_etr, now)
    deps.enrich_with_schedule(data_dict, flabs_dict, team_tipoffs, team_matchups)

    _write_etr_sheet(deps, setup, check, data_dict, force_update)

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
        deps.write_flabs_sheet(services.sheet, flabs_dict)
        flabs_available = bool(flabs_dict)
    else:
        logger.warning("Skipping FLabs projections and optimizer; no FLabs data.")

    combined_dict: ProjectionTable = _empty_projection_table()
    combined_all_dict: ProjectionTable = _empty_projection_table()
    if etr_data_available and flabs_available:
        combined_values, combined_dict, combined_all_dict = deps.create_combined_projections(data_dict, flabs_dict)
        deps.write_combined_sheet(services.sheet, combined_values)
    else:
        logger.warning("Skipping combined projections because ETR or FLabs data is unavailable.")

    lineup_flabs_dict = flabs_dict if flabs_available else _empty_projection_table()
    optimal_lineups, etr_topn_analysis = deps.optimize_lineups(
        data_dict,
        combined_dict,
        lineup_flabs_dict,
        etr_data_available,
        config,
        team_tipoffs,
        team_matchups,
    )

    settings = config.notification_settings
    if services.flabs_disabled:
        flabs_status = "disabled"
    elif services.flabs_service is None:
        flabs_status = "unavailable"
    else:
        flabs_status = "available"
    try:
        deps.handle_notifications_and_changes(
            optimal_lineups,
            services.bot,
            config.required_players,
            config.ignored_players,
            config.constraint_conflicts,
            etr_data_available,
            combined_dict,
            last_updated_on_etr,
            flabs_created_dt,
            flabs_status,
            settings=settings,
            state_store=deps.notification_state_store,
            topn_state_store=deps.topn_notification_state_store,
            now=now,
            etr_dict=data_dict,
            flabs_dict=flabs_all_dict,
            combined_all_dict=combined_all_dict,
            etr_topn_analysis=etr_topn_analysis,
            lineup_check=replace(lineup_check, may_send=running),
        )
    except Exception:
        logger.exception(
            "NOTIFICATION_FAILURE send_notifications=%s notify_lineups=%s etr_available=%s last_updated_file=%s",
            settings.send_notifications,
            list(settings.notify_lineups.keys()),
            etr_data_available,
            last_updated_file,
        )
        raise
    _end_shared_hold(deps, lineup_check, etr_data_available)

    deps.write_final_outputs(
        services.sheet,
        optimal_lineups,
        etr_topn_analysis=etr_topn_analysis,
        ignored_players=services.sheet.get_ignored_players(),
        required_players=config.required_players,
    )

    deps.write_last_updated(
        last_updated_file,
        _etr_timestamp_to_save(
            etr_data_available,
            last_updated_on_etr,
            config.last_updated_etr,
            check.etr_updated_at_is_fallback,
        ),
        flabs_created_dt,
        config.required_players_signature,
        config.ignored_players_signature,
        etr_lineup_solved=_etr_lineup_solved(optimal_lineups, etr_data_available),
    )

    results = RunResults(
        etr_table=data_dict,
        etr_opto=optimal_lineups.get(ETR.key),
        topn_analysis=etr_topn_analysis,
        etr_updated_at=last_updated_on_etr,
        etr_updated_at_is_fallback=check.etr_updated_at_is_fallback,
        team_tipoffs=team_tipoffs,
        captured_at=now,
    )
    _save_run_results(deps, results)
    _request_upload(deps)
    _save_projection_copy(deps, results, config, check)
    _write_nfl_projections(deps, services, now)
    _request_upload(deps)


def _lineup_check(deps: PipelineDeps, config: RunConfig, services: Services, check: UpdateCheck) -> LineupCheck:
    return LineupCheck(
        settings=config.notification_settings,
        bot=services.bot,
        clock=deps.clock,
        day_tipoffs=deps.day_tipoffs,
        etr_check=check.etr_check,
        projections_at=None if check.etr_updated_at_is_fallback else check.last_updated_on_etr,
        stale_alerted=lambda slate: services.etr_cooldown.alert_view().state.stale_alerted_slate == slate,
        change_pending=config.etr_constraints_pending,
    )


def _check_saved_lineup(deps: PipelineDeps, lineup_check: LineupCheck) -> None:
    """A run with no ETR data owes the Lineup check, but not while another run may be changing the lineup."""
    if deps.run_lock.take_alone():  # gives up the shared hold first
        lineup_check.check_saved(deps.notification_state_store)  # loads the state now, and never raises
    deps.run_lock.release()


def _end_shared_hold(deps: PipelineDeps, lineup_check: LineupCheck, etr_data_available: bool) -> None:
    """After the notifications. With no ETR data the run solved no ETR lineup, so it checks the saved one."""
    if etr_data_available:
        deps.run_lock.release()
    else:
        _check_saved_lineup(deps, lineup_check)  # not under the shared hold: another run may be solving


def _request_upload(deps: PipelineDeps) -> None:
    """Best-effort: an upload problem must never change the run."""
    try:
        deps.request_upload()
    except Exception:
        logging.getLogger(__name__).exception("UPLOAD_REQUEST_FAILED")


def _write_nfl_projections(deps: PipelineDeps, services: Services, now: datetime) -> None:
    """Last and best-effort: NBA is already written, so an NFL problem cannot change the run."""
    try:
        deps.write_nfl_projections(services, now)
    except Exception:
        logging.getLogger(__name__).exception("ETR NFL fetch failed")


def _save_run_results(deps: PipelineDeps, results: RunResults) -> None:
    """Best-effort: the uploader builds the browser snapshot from these, and a failure here changes nothing else."""
    try:
        deps.save_run_results(results)
    except Exception:
        logging.getLogger(__name__).exception("RUN_RESULTS_SAVE_FAILED")


def _fetched_its_table(config: RunConfig, check: UpdateCheck) -> bool:
    rerun = config.force_update or config.constraints_changed
    return check.etr_changed or (rerun and check.etr_projections is not None)


def _save_projection_copy(deps: PipelineDeps, results: RunResults, config: RunConfig, check: UpdateCheck) -> None:
    """Best-effort: the history is for later analysis, and a failure here changes nothing else.

    Only a run that took its table from its own ETR fetch saves one (the same rule as ``fetch_etr_data``): a
    cached table can be newer than the update time it runs with, and was not fetched now.
    """
    if not (_fetched_its_table(config, check) and results.etr_table):
        return
    try:
        deps.save_projection_copy(results, config)
    except Exception:
        logging.getLogger(__name__).exception("PROJECTION_COPY_SAVE_FAILED")
