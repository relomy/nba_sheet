"""The snapshot writer replaces the local file, or leaves it in place when the build is skipped."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import cast

from nba_sheet import config
from nba_sheet.paths import repo_file
from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs
from nba_sheet.services.browser_snapshot_writer import write_browser_snapshot
from tests.browser_snapshot_helpers import (
    CAPTURED_AT,
    ETR_UPDATED_AT,
    GOLDEN_SNAPSHOT_PATH,
    etr_opto,
    etr_table,
    golden_etr_table,
    golden_rows,
    golden_tipoffs,
)


def test_writes_the_snapshot_file_and_logs_the_outcome(tmp_path: Path, caplog) -> None:
    path = tmp_path / "browser_snapshot.json"
    path.write_text("previous")
    rows = golden_rows()
    caplog.set_level(logging.INFO)

    write_browser_snapshot(
        path, BrowserSnapshotInputs(golden_etr_table(), etr_opto(rows), ETR_UPDATED_AT, golden_tipoffs(), CAPTURED_AT)
    )

    assert path.read_text() == GOLDEN_SNAPSHOT_PATH.read_text()
    assert f"BROWSER_SNAPSHOT_WRITTEN path={path}" in caplog.text


def test_skipped_build_leaves_the_previous_file(tmp_path: Path, caplog) -> None:
    path = tmp_path / "browser_snapshot.json"
    path.write_text("previous")
    rows = golden_rows()

    write_browser_snapshot(
        path, BrowserSnapshotInputs(etr_table(rows), None, ETR_UPDATED_AT, golden_tipoffs(), CAPTURED_AT)
    )

    assert path.read_text() == "previous"
    assert "BROWSER_SNAPSHOT_SKIPPED reason=no_etr_opto" in caplog.text


def test_missing_etr_update_time_skips(tmp_path: Path, caplog) -> None:
    path = tmp_path / "browser_snapshot.json"
    rows = golden_rows()

    write_browser_snapshot(
        path, BrowserSnapshotInputs(etr_table(rows), etr_opto(rows), None, golden_tipoffs(), CAPTURED_AT)
    )

    assert not path.exists()
    assert "BROWSER_SNAPSHOT_SKIPPED reason=no_etr_update_time" in caplog.text


def test_fallback_etr_update_time_skips_and_preserves_previous_file(tmp_path: Path, caplog) -> None:
    caplog.set_level(logging.INFO)
    path = tmp_path / "browser_snapshot.json"
    path.write_text("previous")
    rows = golden_rows()

    write_browser_snapshot(
        path,
        BrowserSnapshotInputs(
            etr_table=etr_table(rows),
            etr_opto=etr_opto(rows),
            etr_updated_at=ETR_UPDATED_AT,
            team_tipoffs=golden_tipoffs(),
            now=CAPTURED_AT,
            etr_updated_at_is_fallback=True,
        ),
    )

    assert path.read_text() == "previous"
    assert "BROWSER_SNAPSHOT_SKIPPED reason=etr_update_time_fallback" in caplog.text


def test_snapshot_path_defaults_to_an_untracked_repo_file(monkeypatch) -> None:
    monkeypatch.delenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", raising=False)

    assert config.browser_snapshot_path() == repo_file("browser_snapshot.json")


def test_snapshot_path_env_override(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(tmp_path / "snap.json"))
    assert config.browser_snapshot_path() == tmp_path / "snap.json"

    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", "out/snap.json")
    assert config.browser_snapshot_path() == repo_file("out", "snap.json")


def test_rebuild_carries_the_saved_top_lineups(tmp_path: Path) -> None:
    from nba_sheet.services.browser_snapshot_writer import rebuild_browser_snapshot
    from nba_sheet.services.run_results import RunResults, save_run_results
    from nba_sheet.services.types import EtrTopNAnalysis
    from tests.browser_snapshot_helpers import CAPTURED_AT, ETR_UPDATED_AT, TIPOFFS, etr_opto, etr_table

    analysis = {
        "requested_count": 5,
        "found_count": 5,
        "min_lineup_diff": 2,
        "must_have_min_appearances": 3,
        "core_locks": [],
        "must_haves": [],
        "strong_pool": [],
        "ranked_lineups": [],
        "warning": None,
        "exposures": [
            {
                "name": "Ava Point",
                "team": "ATL",
                "position": "PG",
                "appearances": 5,
                "exposure_pct": 100.0,
                "avg_points": 45.0,
            }
        ],
    }
    saved = tmp_path / "run_results.json"
    save_run_results(
        saved,
        RunResults(
            etr_table(), etr_opto(), cast(EtrTopNAnalysis, analysis), ETR_UPDATED_AT, False, TIPOFFS, CAPTURED_AT
        ),
    )

    text = rebuild_browser_snapshot(saved, tmp_path / "snap.json")

    assert text is not None
    assert '"topLineups": {\n    "count": 5,\n    "appearances": {\n      "ava-point-atl": 5' in text
