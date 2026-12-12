import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from nba_sheet.cli.main import main
from nba_sheet.logging import configure_logging

logger = logging.getLogger(__name__)

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover

    def load_dotenv(*_args, **_kwargs):
        return False


# Special hours and intervals
DEFAULT_INTERVAL_MINUTES = 5
SPECIAL_INTERVAL_MINUTES = 2
SPECIAL_HOURS = [18, 19, 20, 21, 22, 23]


def run_main_script():
    """Wrapper to run the main function and log failures."""
    try:
        logger.info("Task started.")
        main()
    except Exception:
        # Top-level guard: a failed run must not stop the scheduler, so catch everything and log the traceback.
        logger.exception("An error occurred during script execution")
    else:
        logger.info("Task completed successfully.")


def schedule_tasks(scheduler):
    """Schedule tasks using APScheduler."""
    # Default 5-minute interval
    scheduler.add_job(
        run_main_script,
        trigger="cron",
        minute=f"*/{DEFAULT_INTERVAL_MINUTES}",
        id="default_task",
    )

    # Special intervals for specific hours
    for hour in SPECIAL_HOURS:
        scheduler.add_job(
            run_main_script,
            trigger="cron",
            hour=hour,
            minute="50-59/2",  # Every 2 minutes during the last 10 minutes
            id=f"special_task_{hour}",
        )

    logger.info("Tasks have been scheduled.")


def start_scheduler():
    """Start the APScheduler."""
    scheduler = BlockingScheduler()
    schedule_tasks(scheduler)
    logger.info("Scheduler started.")
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


def run_cli() -> None:
    load_dotenv()
    configure_logging()
    start_scheduler()


if __name__ == "__main__":
    run_cli()
