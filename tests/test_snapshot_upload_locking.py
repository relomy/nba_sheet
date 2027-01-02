"""Uploads share a running lock and one waiting place, and an upload ends at its time limit."""

import logging
import signal
import threading

import pytest

from nba_sheet import config
from nba_sheet.cli import snapshot_upload
from nba_sheet.services import upload_lock
from tests.snapshot_upload_helpers import (
    HUNG_TEST_SECONDS,
    FakeClient,
    expire_time_limit_now,
    hold_lock,
    lock_is_held,
    no_schedule,
    signal_running_wait,
    wait_for_second_upload,
)

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

RUNNING = "snapshot_upload.running.lock"
WAITING = "snapshot_upload.waiting.lock"


def _run(client, *argv):
    snapshot_upload.run_cli(list(argv), make_client=lambda settings: client, load_schedule=no_schedule)


def test_a_second_upload_waits_for_the_first_then_uploads_the_newest_files(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    config.etr_status_path().write_bytes(b"old")
    first_is_running = threading.Event()
    order = []

    def first_upload():
        with upload_lock.hold_slot():
            second_is_waiting = signal_running_wait(monkeypatch, order)
            first_is_running.set()
            wait_for_second_upload(second_is_waiting)
            config.etr_status_path().write_bytes(b"new")  # saved while the second upload waits
            order.append("first is done")

    thread = threading.Thread(target=first_upload)
    thread.start()
    assert first_is_running.wait(HUNG_TEST_SECONDS)
    client = FakeClient()

    _run(client, "--requested")
    thread.join()

    assert order == ["first is done", "second is running"]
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
        self.remaining = signal.getitimer(signal.ITIMER_REAL)[0]
        expire_time_limit_now()
        threading.Event().wait(HUNG_TEST_SECONDS)


def test_reaching_the_time_limit_ends_the_upload_and_frees_the_locks(monkeypatch, tmp_path, caplog):
    snapshot = tmp_path / "snapshot.json"
    snapshot.write_bytes(b"snapshot")
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(snapshot))
    config.etr_status_path().write_bytes(b"data")
    client = _HangingClient()

    with pytest.raises(TimeoutError):
        snapshot_upload.run_cli(
            [], make_client=lambda settings: client, load_schedule=no_schedule, time_limit_seconds=100
        )

    assert client.attempted == ["browser_snapshot.json"]  # the limit ends the run, not just the file in hand
    assert client.remaining <= 100  # the limit given to the run, not the default
    assert "UPLOAD_TIMEOUT trigger=scheduled limit=100s" in caplog.messages
    assert not lock_is_held(WAITING) and not lock_is_held(RUNNING)


def test_an_upload_is_limited_to_120_seconds_by_default(monkeypatch):
    config.etr_status_path().write_bytes(b"data")
    alarms = []
    remaining = []
    real_alarm = signal.alarm

    def recording_alarm(seconds):
        alarms.append(seconds)
        return real_alarm(seconds)

    monkeypatch.setattr(signal, "alarm", recording_alarm)

    class Client:
        def put_object(self, **_kwargs):
            remaining.append(signal.getitimer(signal.ITIMER_REAL)[0])

    _run(Client())

    assert alarms == [120, 0]
    assert len(remaining) == 1 and 0 < remaining[0] <= 120  # the alarm is armed while the file uploads
