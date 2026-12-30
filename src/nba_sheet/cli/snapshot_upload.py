"""Rebuild the browser snapshot and the NFL files from the saved results, then upload each to R2, once.

Scheduled by its own cron line.
"""

from __future__ import annotations

import argparse
import functools
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from nba_sheet import clock
from nba_sheet import config as app_config
from nba_sheet.logging import configure_logging
from nba_sheet.services.browser_snapshot_writer import rebuild_browser_snapshot
from nba_sheet.services.nfl_dashboard import build_nfl_file, rebuild_nfl_file
from nba_sheet.services.nfl_saved import NflSaved
from nba_sheet.services.nfl_schedule import Schedule, load_schedule
from nba_sheet.services.snapshot_upload import (
    ETR_STATUS_KEY,
    NFL_KEYS,
    SNAPSHOT_KEY,
    ObjectStoreClient,
    R2Settings,
    r2_client,
    upload_snapshot,
)
from nba_sheet.services.upload_lock import TIME_LIMIT_SECONDS, UploadCoalesced, UploadTimedOut, upload_slot

logger = logging.getLogger(__name__)


@dataclass
class _Target:
    """One file to upload: its R2 key, its local file, and the text just built (None when no build happened)."""

    key: str
    path: Path
    built: str | None = None


def run_cli(
    argv: list[str] | None = None,
    *,
    make_client: Callable[[R2Settings], ObjectStoreClient] = r2_client,
    build_nfl: Callable[[NflSaved], str] | None = None,
    load_schedule: Callable[[Path, datetime], Schedule | None] = load_schedule,
    time_limit_seconds: int = TIME_LIMIT_SECONDS,
) -> None:
    """Every file is built and uploaded even when another fails; the first error is then re-raised.

    An unexpected build error is logged and that file's last good build is still uploaded.
    """
    load_dotenv()
    configure_logging()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requested", action="store_true", help="started by a pipeline run, not the schedule")
    trigger = "requested" if parser.parse_args(argv).requested else "scheduled"
    try:
        with upload_slot(time_limit_seconds):
            logger.info("UPLOAD_STARTED trigger=%s", trigger)
            _upload_all(make_client, build_nfl, load_schedule)
    except UploadCoalesced:
        logger.info("UPLOAD_COALESCED trigger=%s", trigger)
    except UploadTimedOut:
        logger.error("UPLOAD_TIMEOUT trigger=%s limit=%ss", trigger, TIME_LIMIT_SECONDS)
        raise TimeoutError(f"upload exceeded {TIME_LIMIT_SECONDS}s") from None


def _upload_all(
    make_client: Callable[[R2Settings], ObjectStoreClient],
    build_nfl: Callable[[NflSaved], str] | None,
    load_schedule: Callable[[Path, datetime], Schedule | None],
) -> None:
    errors: list[Exception] = []
    builder = _nfl_builder(build_nfl, load_schedule)
    snapshot = _Target(SNAPSHOT_KEY, app_config.browser_snapshot_path())
    targets = [snapshot]
    try:
        snapshot.built = rebuild_browser_snapshot(app_config.run_results_path(), snapshot.path)
    except Exception as error:
        logger.exception("BROWSER_SNAPSHOT_FAILED")
        errors.append(error)
    for source, key in NFL_KEYS.items():
        target = _Target(key, app_config.nfl_dashboard_path(source))
        targets.append(target)
        try:
            target.built = rebuild_nfl_file(app_config.nfl_saved_path(source), target.path, source, builder)
        except Exception as error:
            logger.exception("NFL_FILE_FAILED source=%s", source)
            errors.append(error)
    # Last, so the data it describes is already there. The pipeline writes it; nothing is built here.
    targets.append(_Target(ETR_STATUS_KEY, app_config.etr_status_path()))
    errors += _upload(targets, make_client)
    if errors:
        raise errors[0]


def _nfl_builder(
    build_nfl: Callable[[NflSaved], str] | None, load_schedule: Callable[[Path, datetime], Schedule | None]
) -> Callable[[NflSaved], str]:
    """``build_nfl``, or the NFL file builder with kickoffs from the schedule, which is loaded once and may be absent."""
    if build_nfl is not None:
        return build_nfl
    schedule = load_schedule(app_config.nfl_schedule_cache_path(), clock.now(UTC))
    return functools.partial(build_nfl_file, schedule=schedule)


def _present(targets: list[_Target]) -> list[_Target]:
    """The targets with something to upload; the others are logged."""
    present = []
    for target in targets:
        if target.built is not None or target.path.exists():
            present.append(target)
        else:
            _log_missing(target)
    return present


def _log_missing(target: _Target) -> None:
    if target.key == SNAPSHOT_KEY:
        logger.info("SNAPSHOT_UPLOAD_SKIPPED reason=snapshot_missing path=%s", target.path)
    elif target.key == ETR_STATUS_KEY:
        logger.info("ETR_STATUS_UPLOAD_SKIPPED reason=file_missing path=%s", target.path)
    else:
        logger.info("NFL_UPLOAD_SKIPPED reason=file_missing key=%s path=%s", target.key, target.path)


def _upload(targets: list[_Target], make_client: Callable[[R2Settings], ObjectStoreClient]) -> list[Exception]:
    """Upload the text just built, or else the last good file from an earlier run; return the failures."""
    present = _present(targets)
    if not present:
        return []
    settings = R2Settings.from_env()
    if unset := settings.unset_names():
        logger.info("SNAPSHOT_UPLOAD_SKIPPED reason=r2_settings_unset missing=%s", ",".join(unset))
        return []
    client = make_client(settings)
    return [error for target in present if (error := _put(target, client, settings.bucket)) is not None]


def _put(target: _Target, client: ObjectStoreClient, bucket: str) -> Exception | None:
    """Upload one target; a failure is logged and returned so the others still go."""
    try:
        body = target.built.encode("utf-8") if target.built is not None else target.path.read_bytes()
        upload_snapshot(body, client, bucket, target.key)
    except Exception as error:
        logger.exception("UPLOAD_FAILED key=%s", target.key)
        return error
    return None
