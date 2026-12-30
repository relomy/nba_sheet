"""Shared fakes for the snapshot uploader tests."""

from __future__ import annotations

import fcntl
from pathlib import Path
from typing import IO

from nba_sheet import config

SETTINGS = {
    "R2_BUCKET": "test-bucket",
    "R2_ACCOUNT_ID": "test-account",
    "R2_ACCESS_KEY_ID": "test-key-id",
    "R2_SECRET_ACCESS_KEY": "test-secret",
}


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
    """Whether another open file holds the uploader's lock file."""
    with _lock_path(name).open("ab") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False
