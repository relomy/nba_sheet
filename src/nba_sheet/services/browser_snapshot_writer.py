"""Write the run's browser snapshot (docs/browser-snapshot.md) to a local file."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Callable

from nba_sheet.services.browser_snapshot import build_browser_snapshot, snapshot_json
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.types import LineupResult, ProjectionTable, TeamTipoffs

BrowserSnapshotWriter = Callable[
    [ProjectionTable, LineupResult | None, datetime | None, TeamTipoffs, Callable[[], datetime]], None
]

logger = logging.getLogger(__name__)


def write_browser_snapshot(
    path: str | Path,
    etr_table: ProjectionTable,
    etr_opto: LineupResult | None,
    etr_updated_at: datetime | None,
    team_tipoffs: TeamTipoffs,
    clock: Callable[[], datetime],
) -> None:
    """Replace the snapshot file atomically; a skipped build leaves the previous file in place."""
    if etr_updated_at is None:
        logger.warning("BROWSER_SNAPSHOT_SKIPPED reason=no_etr_update_time")
        return
    snapshot = build_browser_snapshot(etr_table, etr_opto, etr_updated_at, team_tipoffs, clock)
    if snapshot is None:
        return
    atomic_write_text(path, snapshot_json(snapshot))
    logger.info("BROWSER_SNAPSHOT_WRITTEN path=%s players=%d", path, len(snapshot["players"]))
