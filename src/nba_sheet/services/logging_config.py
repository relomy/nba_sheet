import logging
import logging.handlers
import os
from datetime import datetime


def setup_logging(log_dir="logs", log_level=logging.DEBUG):
    """
    Sets up logging for the application, avoiding duplicate handlers.

    Args:
        log_dir (str): Directory where log files will be stored.
        log_level (int): Logging level (e.g., logging.DEBUG, logging.INFO).
    """
    # Ensure the log directory exists
    os.makedirs(log_dir, exist_ok=True)

    # Define log file name with daily rotation
    log_filename = os.path.join(log_dir, f"{datetime.now():%Y-%m-%d}.log")

    # Check if handlers are already set up
    root_logger = logging.getLogger()
    if root_logger.hasHandlers():
        root_logger.info("Logging is already set up. Skipping reconfiguration.")
        return

    # Create formatters
    formatter = logging.Formatter(
        "%(asctime)s %(name)-20s %(levelname)-8s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)

    # File handler with rotation (one log file per day, retain last 7 days)
    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_filename, when="midnight", backupCount=7
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(formatter)

    # Set up root logger
    root_logger.setLevel(log_level)
    root_logger.addHandler(console_handler)
    root_logger.addHandler(file_handler)

    # Set DEBUG level for specific loggers
    script_loggers = ["__main__", "services", "services.implementations"]
    for logger_name in script_loggers:
        logging.getLogger(logger_name).setLevel(logging.DEBUG)

    # Suppress overly verbose loggers
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("tzlocal").setLevel(logging.WARNING)
    logging.getLogger("googleapiclient").setLevel(logging.WARNING)
    logging.getLogger("pulp").setLevel(logging.WARNING)
    logging.getLogger("google_auth_httplib2").setLevel(logging.WARNING)
    logging.getLogger("httplib2").setLevel(logging.WARNING)

    logging.info("Logging setup complete. Logs will be written to %s", log_dir)
