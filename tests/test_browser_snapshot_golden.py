"""Contract test: the builder's JSON equals the committed golden snapshot.

web/src/snapshot.test.ts parses the same file with the browser's parser. To regenerate after an intended
change, run with UPDATE_BROWSER_SNAPSHOT_GOLDEN=1 and review the diff.
"""

from __future__ import annotations

import os

from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs, build_browser_snapshot, snapshot_json
from tests.browser_snapshot_helpers import (
    ETR_UPDATED_AT,
    GOLDEN_SNAPSHOT_PATH,
    etr_opto,
    fixed_clock,
    golden_etr_table,
    golden_rows,
    golden_tipoffs,
)


def test_builder_output_matches_committed_golden_snapshot() -> None:
    rows = golden_rows()
    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(golden_etr_table(), etr_opto(rows), ETR_UPDATED_AT, golden_tipoffs(), fixed_clock)
    )
    assert snapshot is not None

    if os.environ.get("UPDATE_BROWSER_SNAPSHOT_GOLDEN"):
        GOLDEN_SNAPSHOT_PATH.write_text(snapshot_json(snapshot))

    assert snapshot_json(snapshot) == GOLDEN_SNAPSHOT_PATH.read_text()
