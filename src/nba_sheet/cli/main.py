from __future__ import annotations

import argparse
import logging
from datetime import UTC
from functools import partial

from dfs_common.discord import WebhookSender

from nba_sheet import clock
from nba_sheet import config as app_config
from nba_sheet.logging import configure_logging
from nba_sheet.pipeline import PipelineDeps, run_pipeline
from nba_sheet.services.data_fetch import (
    enrich_with_schedule,
    fetch_etr_data,
    fetch_flabs_data,
    get_schedule_data,
)
from nba_sheet.services.etr_nfl import publish_nfl_projections, report_nfl_status
from nba_sheet.services.file_handler import write_last_updated
from nba_sheet.services.final_outputs import write_final_outputs
from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore
from nba_sheet.services.lineup_pipeline import optimize_lineups
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.pipeline_types import RunConfig
from nba_sheet.services.projection_history import save_projection_copy
from nba_sheet.services.projections_pipeline import (
    create_combined_projections,
    process_flabs_projections,
    write_combined_sheet,
    write_etr_sheet,
    write_flabs_sheet,
)
from nba_sheet.services.run_lock import RunLock
from nba_sheet.services.run_results import RunResults, save_run_results
from nba_sheet.services.run_setup import check_update_conditions, setup_services_and_config
from nba_sheet.services.slate_window import production_day_tipoffs
from nba_sheet.services.topn_structure_notification_state import JsonFileTopNNotificationStateStore
from nba_sheet.services.upload_request import request_upload

__all__ = ["WebhookSender", "main", "parse_arguments", "run_cli"]

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover

    def load_dotenv(*_args, **_kwargs):
        return False


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Run the ETR lineup updater.")
    parser.add_argument(
        "-f",
        "--force-update",
        action="store_true",
        help="Force an update even if ETR last updated is the same.",
    )
    return parser.parse_args(argv)


def _save_projection_copy(results: RunResults, config: RunConfig) -> None:
    path = save_projection_copy(
        app_config.projection_history_dir_path(),
        results,
        required_players=config.required_players,
        ignored_players=config.ignored_players,
    )
    if path is not None:
        logging.getLogger(__name__).info("PROJECTION_COPY_SAVED file=%s", path.name)


def main(force_update: bool = False) -> None:
    logger = logging.getLogger(__name__)
    logger.info("Starting main function.")

    deps = PipelineDeps(
        setup_services_and_config=setup_services_and_config,
        check_update_conditions=check_update_conditions,
        fetch_etr_data=fetch_etr_data,
        fetch_flabs_data=fetch_flabs_data,
        get_schedule_data=get_schedule_data,
        enrich_with_schedule=enrich_with_schedule,
        write_etr_sheet=write_etr_sheet,
        process_flabs_projections=process_flabs_projections,
        write_flabs_sheet=write_flabs_sheet,
        create_combined_projections=create_combined_projections,
        write_combined_sheet=write_combined_sheet,
        optimize_lineups=optimize_lineups,
        handle_notifications_and_changes=handle_notifications_and_changes,
        write_final_outputs=write_final_outputs,
        write_last_updated=write_last_updated,
        save_run_results=partial(save_run_results, app_config.run_results_path()),
        notification_state_store=JsonFileNotificationStateStore(app_config.optimized_lineups_path()),
        topn_notification_state_store=JsonFileTopNNotificationStateStore(app_config.topn_notification_state_path()),
        clock=partial(clock.now, UTC),
        write_nfl_projections=publish_nfl_projections,
        report_nfl_status=report_nfl_status,
        request_upload=request_upload,
        save_projection_copy=_save_projection_copy,
        day_tipoffs=production_day_tipoffs,
        run_lock=RunLock(app_config.optimized_lineups_path().with_suffix(".run.lock")),
    )

    run_pipeline(
        deps,
        force_update=force_update,
        last_updated_file=str(app_config.last_updated_path()),
    )


def _mark_success() -> None:
    """Best-effort: a marker that cannot be written changes neither the run nor its exit code."""
    try:
        path = app_config.last_success_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    except OSError:
        logging.getLogger(__name__).exception("SUCCESS_MARKER_WRITE_FAILED")


def run_cli(argv: list[str] | None = None) -> None:
    load_dotenv()
    configure_logging()
    logger = logging.getLogger(__name__)
    try:
        args = parse_arguments(argv)
        main(force_update=args.force_update)
    except Exception:
        logger.exception("Unhandled error in main.")
    else:
        _mark_success()


if __name__ == "__main__":
    run_cli()
