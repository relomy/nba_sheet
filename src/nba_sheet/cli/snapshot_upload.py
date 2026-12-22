"""Upload the latest browser snapshot to R2, once. Scheduled by its own cron line."""

from __future__ import annotations

import argparse
import logging
from collections.abc import Callable

from dotenv import load_dotenv

from nba_sheet import config as app_config
from nba_sheet.logging import configure_logging
from nba_sheet.services.snapshot_upload import ObjectStoreClient, R2Settings, r2_client, upload_snapshot

logger = logging.getLogger(__name__)


def run_cli(
    argv: list[str] | None = None, *, make_client: Callable[[R2Settings], ObjectStoreClient] = r2_client
) -> None:
    """Upload errors are not caught: the process prints the traceback and exits nonzero."""
    load_dotenv()
    configure_logging()
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    path = app_config.browser_snapshot_path()
    if not path.exists():
        logger.info("SNAPSHOT_UPLOAD_SKIPPED reason=snapshot_missing path=%s", path)
        return
    settings = R2Settings.from_env()
    if unset := settings.unset_names():
        logger.info("SNAPSHOT_UPLOAD_SKIPPED reason=r2_settings_unset missing=%s", ",".join(unset))
        return
    upload_snapshot(path, make_client(settings), settings.bucket)
