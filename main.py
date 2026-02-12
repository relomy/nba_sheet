from __future__ import annotations

import argparse
import logging

from dfs_common.discord import WebhookSender

from pipeline import PipelineDeps, run_pipeline
from services.data_fetch import (
    enrich_with_schedule,
    fetch_etr_data,
    fetch_flabs_data,
    get_schedule_data,
)
from services.file_handler import write_last_updated
from services.final_outputs import write_final_outputs
from services.lineup_pipeline import optimize_lineups
from services.logging_config import setup_logging
from services.notifications_pipeline import handle_notifications_and_changes
from services.projections_pipeline import (
    create_combined_projections,
    process_flabs_projections,
    write_combined_sheet,
    write_etr_sheet,
    write_flabs_sheet,
)
from services.run_setup import check_update_conditions, setup_services_and_config

LAST_UPDATED_FILE = "last_updated.json"
__all__ = ["WebhookSender", "main", "parse_arguments"]

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    def load_dotenv(*_args, **_kwargs):
        return False


def parse_arguments() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Run the ETR lineup updater.")
    parser.add_argument(
        "-f",
        "--force-update",
        action="store_true",
        help="Force an update even if ETR last updated is the same.",
    )
    return parser.parse_args()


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
    )

    run_pipeline(deps, force_update=force_update, last_updated_file=LAST_UPDATED_FILE)


if __name__ == "__main__":
    load_dotenv()
    setup_logging()
    logger = logging.getLogger(__name__)
    try:
        args: argparse.Namespace = parse_arguments()
        main(force_update=args.force_update)
    except Exception:
        logger.exception("Unhandled error in main.")
