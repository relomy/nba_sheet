"""Write the run's browser snapshot (docs/browser-snapshot.md) to a local file."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs, build_browser_snapshot, snapshot_json
from nba_sheet.services.file_handler import atomic_write_text

BrowserSnapshotWriter = Callable[[BrowserSnapshotInputs], None]

logger = logging.getLogger(__name__)


def write_browser_snapshot(path: str | Path, inputs: BrowserSnapshotInputs) -> None:
    """Replace the snapshot file atomically; a skipped build leaves the previous file in place."""
    if inputs.etr_updated_at_is_fallback:
        logger.info("BROWSER_SNAPSHOT_SKIPPED reason=etr_update_time_fallback")
        return
    snapshot = build_browser_snapshot(inputs)
    if snapshot is None:
        return
    atomic_write_text(path, snapshot_json(snapshot))
    logger.info("BROWSER_SNAPSHOT_WRITTEN path=%s players=%d", path, len(snapshot["players"]))
