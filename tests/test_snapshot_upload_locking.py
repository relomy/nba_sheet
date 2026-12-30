"""Uploads share a running lock and one waiting place, and an upload ends at its time limit."""

import logging
import threading
import time

import pytest

from nba_sheet import config
from nba_sheet.cli import snapshot_upload
from nba_sheet.services import upload_lock
from tests.snapshot_upload_helpers import FakeClient, no_schedule

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

RUNNING = "snapshot_upload.running.lock"
WAITING = "snapshot_upload.waiting.lock"


def _run(client, *argv):
    snapshot_upload.run_cli(list(argv), make_client=lambda settings: client, load_schedule=no_schedule)


def _is_held(name):
    lock = upload_lock._lock(name, blocking=False)
    if lock is None:
        return True
    lock.close()
    return False


def test_a_second_upload_waits_for_the_first_then_uploads_the_newest_files(caplog):
    caplog.set_level(logging.INFO)
    config.etr_status_path().write_bytes(b"old")
    running = upload_lock._lock(RUNNING, blocking=True)
    seen_waiting = []

    def finish_first_upload():
        deadline = time.monotonic() + 10
        while not _is_held(WAITING) and time.monotonic() < deadline:
            time.sleep(0.01)
        seen_waiting.append(_is_held(WAITING))
        config.etr_status_path().write_bytes(b"new")  # saved while the second upload waits
        assert running is not None
        running.close()

    thread = threading.Thread(target=finish_first_upload)
    thread.start()
    client = FakeClient()

    _run(client, "--requested")
    thread.join()

    assert seen_waiting == [True]
    assert [put["Body"] for put in client.puts] == [b"new"]
    assert "UPLOAD_STARTED trigger=requested" in caplog.messages
    assert not _is_held(WAITING) and not _is_held(RUNNING)


def test_a_third_upload_exits_without_uploading_and_counts_as_success(caplog):
    caplog.set_level(logging.INFO)
    config.etr_status_path().write_bytes(b"data")
    waiting = upload_lock._lock(WAITING, blocking=False)
    client = FakeClient()

    _run(client, "--requested")

    assert client.puts == []
    assert "UPLOAD_COALESCED trigger=requested" in caplog.messages
    assert waiting is not None
    waiting.close()


def test_reaching_the_time_limit_ends_the_upload_and_frees_the_locks(monkeypatch, caplog):
    real = upload_lock.upload_slot
    monkeypatch.setattr(snapshot_upload, "upload_slot", lambda: real(1))
    never = threading.Event()
    monkeypatch.setattr(snapshot_upload, "rebuild_browser_snapshot", lambda *_: never.wait(10))

    with pytest.raises(TimeoutError):
        _run(FakeClient())

    assert "UPLOAD_TIMEOUT" in caplog.text
    assert not _is_held(WAITING) and not _is_held(RUNNING)
