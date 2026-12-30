"""Locks and a time limit for one upload, so requested and scheduled uploads never write the same files at once.

At most one upload runs and one waits. The waiting upload gives up its place only once it holds the running lock and
before it reads any file, so a further request can exit: the waiting upload will pick up the newest files.
"""

from __future__ import annotations

import fcntl
import signal
from collections.abc import Generator
from contextlib import contextmanager
from types import FrameType
from typing import IO

from nba_sheet import config as app_config

TIME_LIMIT_SECONDS = 120


class UploadTimedOut(BaseException):
    """Raised at the time limit. Not an ``Exception``, so a per-file ``except Exception`` cannot keep the upload going."""


class UploadCoalesced(Exception):
    """Another upload is already waiting, so this request has nothing to add."""


def _open(name: str) -> IO[bytes]:
    directory = app_config.upload_lock_dir_path()
    directory.mkdir(parents=True, exist_ok=True)
    return (directory / name).open("ab")


def _acquire(name: str) -> IO[bytes]:
    """The open lock file, once its lock is held; waits as long as it takes. Closing it releases the lock."""
    handle = _open(name)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
    except BaseException:
        handle.close()
        raise
    return handle


def _try_acquire(name: str) -> IO[bytes] | None:
    """The open lock file with its lock held, or None when another process already holds it."""
    handle = _open(name)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    except BaseException:
        handle.close()
        raise
    return handle


@contextmanager
def time_limit(seconds: int) -> Generator[None]:
    """End the block with ``UploadTimedOut`` after ``seconds``, any wait included."""

    def expire(_signum: int, _frame: FrameType | None) -> None:
        raise UploadTimedOut

    previous = signal.signal(signal.SIGALRM, expire)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.signal(signal.SIGALRM, signal.SIG_IGN)  # the block is over: an alarm that fires now must do nothing
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


@contextmanager
def hold_slot() -> Generator[None]:
    """Hold the running lock for the block; raise ``UploadCoalesced`` if one upload is already waiting."""
    waiting = _try_acquire("snapshot_upload.waiting.lock")
    if waiting is None:
        raise UploadCoalesced
    try:
        running = _acquire("snapshot_upload.running.lock")
    finally:
        waiting.close()  # only after the running lock is held (or the wait has ended)
    try:
        yield
    finally:
        running.close()


@contextmanager
def upload_slot(seconds: int = TIME_LIMIT_SECONDS) -> Generator[None]:
    """``hold_slot`` within the time limit, which counts any wait."""
    with time_limit(seconds), hold_slot():
        yield
