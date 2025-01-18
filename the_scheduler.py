import logging
from datetime import datetime
from apscheduler.schedulers.blocking import BlockingScheduler
from services.logging_config import setup_logging
from main import main  # Assuming your script's main function is named `main`

logger = logging.getLogger(__name__)

# Special hours and intervals
DEFAULT_INTERVAL_MINUTES = 5
SPECIAL_INTERVAL_MINUTES = 2
SPECIAL_HOURS = [18, 19, 20, 21, 22, 23]


def run_main_script():
    """Wrapper to run the main function and log failures."""
    try:
        logger.info("Task started.")
        main()
    except Exception as ex:
        logger.error("An error occurred during script execution: %s", ex)
    else:
        logger.info("Task completed successfully.")

    # Log the next execution time (APS handles scheduling, so no need to calculate manually)
    now = datetime.now()
    logger.info("Task completed at %s", now.strftime("%Y-%m-%d %H:%M:%S"))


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


if __name__ == "__main__":
    setup_logging()
    start_scheduler()
