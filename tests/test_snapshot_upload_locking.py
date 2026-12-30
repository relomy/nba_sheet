"""Uploads share a running lock and one waiting place, and an upload ends at its time limit."""

import logging
import signal
import threading
import time

import pytest

from nba_sheet import config
from nba_sheet.cli import snapshot_upload
from nba_sheet.services import upload_lock
from tests.snapshot_upload_helpers import FakeClient, hold_lock, lock_is_held, no_schedule

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

RUNNING = "snapshot_upload.running.lock"
WAITING = "snapshot_upload.waiting.lock"


def _run(client, *argv):
    snapshot_upload.run_cli(list(argv), make_client=lambda settings: client, load_schedule=no_schedule)


def test_a_second_upload_waits_for_the_first_then_uploads_the_newest_files(caplog):
    caplog.set_level(logging.INFO)
    config.etr_status_path().write_bytes(b"old")
    first_is_running = threading.Event()
    seen_waiting = []

    def first_upload():
        with upload_lock.hold_slot():
            first_is_running.set()
            deadline = time.monotonic() + 10
            while not lock_is_held(WAITING) and time.monotonic() < deadline:
                time.sleep(0.01)
            seen_waiting.append(lock_is_held(WAITING))
            config.etr_status_path().write_bytes(b"new")  # saved while the second upload waits

    thread = threading.Thread(target=first_upload)
    thread.start()
    assert first_is_running.wait(10)
    client = FakeClient()

    _run(client, "--requested")
    thread.join()

    assert seen_waiting == [True]
    assert [put["Body"] for put in client.puts] == [b"new"]
    assert "UPLOAD_STARTED trigger=requested" in caplog.messages
    assert not lock_is_held(WAITING) and not lock_is_held(RUNNING)


def test_a_third_upload_exits_without_uploading_and_counts_as_success(caplog):
    caplog.set_level(logging.INFO)
    config.etr_status_path().write_bytes(b"data")
    waiting = hold_lock(WAITING)  # another upload is already waiting
    client = FakeClient()

    _run(client, "--requested")

    assert client.puts == []
    assert "UPLOAD_COALESCED trigger=requested" in caplog.messages
    waiting.close()


class _HangingClient:
    """A storage client whose upload never finishes."""

    def __init__(self):
        self.attempted = []

    def put_object(self, **kwargs):
        self.attempted.append(kwargs["Key"])
        threading.Event().wait(10)


def test_reaching_the_time_limit_ends_the_upload_and_frees_the_locks(monkeypatch, tmp_path, caplog):
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_bytes(b"snapshot")
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(snapshot))
    config.etr_status_path().write_bytes(b"data")
    client = _HangingClient()

    with pytest.raises(TimeoutError):
        snapshot_upload.run_cli(
            [], make_client=lambda settings: client, load_schedule=no_schedule, time_limit_seconds=1
        )

    assert client.attempted == ["browser_snapshot.json"]  # the limit ends the run, not just the file in hand
    assert "UPLOAD_TIMEOUT trigger=scheduled limit=1s" in caplog.messages
    assert not lock_is_held(WAITING) and not lock_is_held(RUNNING)


def test_an_upload_is_limited_to_120_seconds_by_default():
    config.etr_status_path().write_bytes(b"data")
    remaining = []

    class Client:
        def put_object(self, **_kwargs):
            remaining.append(signal.getitimer(signal.ITIMER_REAL)[0])

    _run(Client())

    assert len(remaining) == 1 and 110 < remaining[0] <= 120
