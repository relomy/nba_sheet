"""Rebuild the browser snapshot from the last run's saved results, then upload it to R2, once.

Scheduled by its own cron line.
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable
from pathlib import Path

from dotenv import load_dotenv

from nba_sheet import config as app_config
from nba_sheet.logging import configure_logging
from nba_sheet.services.browser_snapshot_writer import rebuild_browser_snapshot
from nba_sheet.services.snapshot_upload import ObjectStoreClient, R2Settings, r2_client, upload_snapshot

logger = logging.getLogger(__name__)


def run_cli(
    argv: list[str] | None = None, *, make_client: Callable[[R2Settings], ObjectStoreClient] = r2_client
) -> None:
    """Upload errors are not caught: the process prints the traceback and exits nonzero.

    An unexpected build error is logged and the last good snapshot is still uploaded; the error is then re-raised.
    """
    load_dotenv()
    configure_logging()
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    path = app_config.browser_snapshot_path()
    build_error: Exception | None = None
    built: str | None = None
    try:
        built = rebuild_browser_snapshot(app_config.run_results_path(), path)
    except Exception as error:
        logger.exception("BROWSER_SNAPSHOT_FAILED")
        build_error = error
    _upload(path, built, make_client)
    if build_error is not None:
        raise build_error


def _upload(path: Path, built: str | None, make_client: Callable[[R2Settings], ObjectStoreClient]) -> None:
    """Upload the text just built, or else the last good file from an earlier run."""
    if built is None and not path.exists():
        logger.info("SNAPSHOT_UPLOAD_SKIPPED reason=snapshot_missing path=%s", path)
        return
    settings = R2Settings.from_env()
    if unset := settings.unset_names():
        logger.info("SNAPSHOT_UPLOAD_SKIPPED reason=r2_settings_unset missing=%s", ",".join(unset))
        return
    body = built.encode("utf-8") if built is not None else path.read_bytes()
    upload_snapshot(body, make_client(settings), settings.bucket)
