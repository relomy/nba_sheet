"""Central logging setup for nba_sheet entrypoints."""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path

from nba_sheet import clock
from nba_sheet.paths import repo_file

NOISY_LIBRARY_LOGGERS = ("googleapiclient.discovery", "urllib3", "pulp.apis.core", "boto3", "botocore", "s3transfer")
_HANDLER_MARKER = "_nba_sheet_configured_handler"
_HANDLER_KIND = "_nba_sheet_handler_kind"
_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def _resolve_level(default: str = "DEBUG") -> int:
    level_name = os.getenv("LOG_LEVEL", default).upper()
    return getattr(logging, level_name, logging.DEBUG)


def _configure_library_log_levels() -> None:
    for logger_name in NOISY_LIBRARY_LOGGERS:
        logging.getLogger(logger_name).setLevel(logging.INFO)


def _logs_dir_path() -> Path:
    raw = os.getenv("NBA_SHEET_LOG_DIR")
    if not raw:
        return repo_file("logs")
    path = Path(raw)
    if path.is_absolute():
        return path
    return repo_file(raw)


def _log_file_path(now: datetime) -> Path:
    return _logs_dir_path() / f"{now:%Y-%m-%d}.log"


def _has_marked_handler(logger: logging.Logger, kind: str) -> bool:
    for handler in logger.handlers:
        if getattr(handler, _HANDLER_MARKER, False) and getattr(handler, _HANDLER_KIND, None) == kind:
            return True
    return False


def _mark_handler(handler: logging.Handler, kind: str) -> None:
    setattr(handler, _HANDLER_MARKER, True)
    setattr(handler, _HANDLER_KIND, kind)


def configure_logging() -> logging.Logger:
    logger = logging.getLogger()
    if not _has_marked_handler(logger, "stream"):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(_FORMAT))
        _mark_handler(handler, "stream")
        logger.addHandler(handler)

    if not _has_marked_handler(logger, "file"):
        try:
            # Logging setup is an entry point, so it reads the clock itself.
            log_file = _log_file_path(clock.now())  # naive local time: the log file is named for the local date
            log_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setFormatter(logging.Formatter(_FORMAT))
            _mark_handler(file_handler, "file")
            logger.addHandler(file_handler)
        except OSError:
            logger.warning("Unable to initialize file logging under %s.", _logs_dir_path())

    logger.setLevel(_resolve_level())
    _configure_library_log_levels()
    return logger
