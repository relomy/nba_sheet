"""Shared fakes for the snapshot uploader tests."""

from __future__ import annotations

import fcntl
import signal
import threading
from pathlib import Path
from types import FrameType
from typing import IO

import pytest

from nba_sheet import config
from nba_sheet.services import upload_lock

SETTINGS = {
    "R2_BUCKET": "test-bucket",
    "R2_ACCOUNT_ID": "test-account",
    "R2_ACCESS_KEY_ID": "test-key-id",
    "R2_SECRET_ACCESS_KEY": "test-secret",
}
RUNNING = "snapshot_upload.running.lock"
WAITING = "snapshot_upload.waiting.lock"
HUNG_TEST_SECONDS = 60
"""Only ends a test that has hung: no test may pass or fail on how long a step took."""


class FakeClient:
    def __init__(self):
        self.puts = []

    def put_object(self, **kwargs):
        self.puts.append(kwargs)


def no_schedule(*_) -> None:
    """A ``load_schedule`` fake for ``run_cli``: no kickoff times, and no network."""


def _lock_path(name: str) -> Path:
    config.upload_lock_dir_path().mkdir(parents=True, exist_ok=True)
    return config.upload_lock_dir_path() / name


def hold_lock(name: str) -> IO[bytes]:
    """Hold one of the uploader's lock files the way another upload process would; close it to release."""
    handle = _lock_path(name).open("ab")
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handle


def lock_is_held(name: str) -> bool:
    """Whether another open file holds the uploader's lock file.

    It looks by taking the lock for an instant, so call it only when no upload can be trying to take that lock.
    """
    with _lock_path(name).open("ab") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def watch_running_lock_request(monkeypatch: pytest.MonkeyPatch, order: list[str]) -> threading.Event:
    """An event set when the next upload calls for the running lock; ``order`` records when it gets it.

    Call this once the first upload holds the running lock. The upload that sets the event already holds the waiting
    lock, and cannot get the running lock until the first one releases it.
    """
    reached = threading.Event()
    acquire = upload_lock._acquire

    def signalling_acquire(name: str) -> IO[bytes]:
        reached.set()
        handle = acquire(name)
        order.append("second is running")
        return handle

    monkeypatch.setattr(upload_lock, "_acquire", signalling_acquire)
    return reached


def wait_for_second_upload(reached: threading.Event) -> None:
    """Return once the second upload holds the waiting lock and is about to ask for the running lock."""
    assert reached.wait(HUNG_TEST_SECONDS)
    assert lock_is_held(WAITING)  # safe: that upload has finished taking it


def expire_time_limit_now(limit_seconds: int) -> None:
    """Bring the alarm of the running ``limit_seconds`` time limit forward, into the step about to start.

    The alarm repeats until its handler runs: a signal that lands just before a call blocks is not acted on, and only a
    later one interrupts that call. The limit's own handler is run once.
    """
    assert 0 < signal.getitimer(signal.ITIMER_REAL)[0] <= limit_seconds  # the code under test armed it
    expire = signal.getsignal(signal.SIGALRM)
    assert callable(expire)
    expired = False

    def expire_once(signum: int, frame: FrameType | None) -> None:
        nonlocal expired
        if not expired:
            expired = True
            signal.setitimer(signal.ITIMER_REAL, 0)
            expire(signum, frame)

    signal.signal(signal.SIGALRM, expire_once)
    signal.setitimer(signal.ITIMER_REAL, 0.01, 0.01)
