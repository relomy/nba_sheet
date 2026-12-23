"""Build the browser snapshot (docs/browser-snapshot.md) from the saved run results and write it locally."""

from __future__ import annotations

import logging
from pathlib import Path

from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs, build_browser_snapshot, snapshot_json
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.run_results import RunResultsError, load_run_results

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


def rebuild_browser_snapshot(results_path: str | Path, snapshot_path: str | Path) -> None:
    """Rebuild the snapshot file from the saved run results; whenever no build is possible the file stays as is.

    Missing or unreadable results are logged and skipped. An unexpected build error propagates.
    """
    try:
        results = load_run_results(results_path)
    except RunResultsError as error:
        logger.warning("BROWSER_SNAPSHOT_SKIPPED reason=%s", error)
        return
    write_browser_snapshot(
        snapshot_path,
        BrowserSnapshotInputs(
            results.etr_table,
            results.etr_opto,
            results.etr_updated_at,
            results.team_tipoffs,
            results.captured_at,
            results.etr_updated_at_is_fallback,
        ),
    )
