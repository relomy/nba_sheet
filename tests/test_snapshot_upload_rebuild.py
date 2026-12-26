"""The uploader rebuilds the snapshot from the saved run results before uploading (made-up players only)."""

from __future__ import annotations

import logging
from datetime import datetime

import pytest

from nba_sheet.cli import snapshot_upload
from nba_sheet.services import browser_snapshot_writer
from nba_sheet.services.run_results import RunResults, save_run_results
from tests.browser_snapshot_helpers import (
    CAPTURED_AT,
    ETR_UPDATED_AT,
    GOLDEN_SNAPSHOT_PATH,
    etr_opto,
    golden_etr_table,
    golden_rows,
    golden_tipoffs,
)
from tests.snapshot_upload_helpers import FakeClient, no_schedule


def results(**changes) -> RunResults:
    base = RunResults(
        etr_table=golden_etr_table(),
        etr_opto=etr_opto(golden_rows()),
        topn_analysis=None,
        etr_updated_at=ETR_UPDATED_AT,
        etr_updated_at_is_fallback=False,
        team_tipoffs=golden_tipoffs(),
        captured_at=CAPTURED_AT,
    )
    return RunResults(**{**base.__dict__, **changes})


@pytest.fixture
def files(hermetic_entry_point, monkeypatch, tmp_path):
    snapshot = tmp_path / "browser_snapshot.json"
    saved = tmp_path / "run_results.json"
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(snapshot))
    monkeypatch.setenv("NBA_SHEET_RUN_RESULTS_FILE", str(saved))
    return snapshot, saved


def run(client=None):
    client = client or FakeClient()
    snapshot_upload.run_cli([], make_client=lambda settings: client, load_schedule=no_schedule)
    return client


def test_builds_from_saved_results_and_uploads_the_built_bytes(files):
    snapshot, saved = files
    snapshot.write_text("old build")
    save_run_results(saved, results())

    client = run()

    assert snapshot.read_text() == GOLDEN_SNAPSHOT_PATH.read_text()
    assert [put["Body"] for put in client.puts] == [GOLDEN_SNAPSHOT_PATH.read_bytes()]


def test_builder_change_reaches_the_next_run_with_no_new_pipeline_run(files, monkeypatch):
    snapshot, saved = files
    save_run_results(saved, results())
    run()
    first = snapshot.read_bytes()
    original = browser_snapshot_writer.snapshot_json
    monkeypatch.setattr(browser_snapshot_writer, "snapshot_json", lambda snap: original(snap).upper())

    client = run()

    assert client.puts[0]["Body"] == first.upper()


def test_rebuilding_twice_is_byte_identical(files):
    snapshot, saved = files
    save_run_results(saved, results())

    run()
    first = snapshot.read_bytes()
    run()

    assert snapshot.read_bytes() == first


def test_missing_results_upload_the_existing_snapshot(files, caplog):
    snapshot, saved = files
    snapshot.write_text("last good")
    caplog.set_level(logging.INFO)

    client = run()

    assert [put["Body"] for put in client.puts] == [b"last good"]
    assert f"BROWSER_SNAPSHOT_SKIPPED reason=run_results_missing path={saved}" in caplog.messages


def test_unreadable_results_upload_the_existing_snapshot(files, caplog):
    snapshot, saved = files
    snapshot.write_text("last good")
    saved.write_text("{half written")

    client = run()

    assert [put["Body"] for put in client.puts] == [b"last good"]
    assert "BROWSER_SNAPSHOT_SKIPPED reason=run_results_unreadable" in caplog.text


def test_skipped_build_keeps_last_good_and_logs_the_reason(files, caplog):
    snapshot, saved = files
    snapshot.write_text("last good")
    save_run_results(saved, results(etr_updated_at_is_fallback=True))
    caplog.set_level(logging.INFO)

    client = run()

    assert [put["Body"] for put in client.puts] == [b"last good"]
    assert "BROWSER_SNAPSHOT_SKIPPED reason=etr_update_time_fallback" in caplog.messages


def test_naive_time_is_an_unexpected_build_error_that_uploads_then_exits_nonzero(files, caplog):
    snapshot, saved = files
    snapshot.write_text("last good")
    save_run_results(saved, results(captured_at=datetime(2026, 12, 4, 19, 7)))
    client = FakeClient()

    with pytest.raises(ValueError, match="timezone-aware"):
        run(client)

    assert [put["Body"] for put in client.puts] == [b"last good"]
    assert "BROWSER_SNAPSHOT_FAILED" in caplog.text


def test_rebuild_returns_the_text_it_wrote_and_none_when_it_skipped(files):
    snapshot, saved = files
    snapshot.write_text("last good")

    assert browser_snapshot_writer.rebuild_browser_snapshot(saved, snapshot) is None

    save_run_results(saved, results())
    assert browser_snapshot_writer.rebuild_browser_snapshot(saved, snapshot) == GOLDEN_SNAPSHOT_PATH.read_text()

    save_run_results(saved, results(etr_updated_at_is_fallback=True))
    assert browser_snapshot_writer.rebuild_browser_snapshot(saved, snapshot) is None


def test_uploads_the_text_it_built_not_a_re_read_of_the_file(files, monkeypatch):
    _, saved = files
    save_run_results(saved, results())
    monkeypatch.setattr(browser_snapshot_writer, "atomic_write_text", lambda path, text: path.write_text("swapped"))

    client = run()

    assert [put["Body"] for put in client.puts] == [GOLDEN_SNAPSHOT_PATH.read_bytes()]
