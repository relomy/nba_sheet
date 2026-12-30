"""The real request starts a detached uploader only when the setting is on, and a failed start is only logged."""

import subprocess
import sys
import threading
import types

from nba_sheet import config
from nba_sheet.services import upload_request


def _spy(monkeypatch, error=None):
    started = []

    def popen(command, **kwargs):
        if error:
            raise error
        started.append((command, kwargs))
        return types.SimpleNamespace(wait=lambda: 0)

    monkeypatch.setattr(subprocess, "Popen", popen)
    return started


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("NBA_SHEET_REQUEST_UPLOADS", raising=False)
    started = _spy(monkeypatch)

    upload_request.request_upload()

    assert started == []


def test_on_starts_a_detached_requested_upload(monkeypatch):
    monkeypatch.setenv("NBA_SHEET_REQUEST_UPLOADS", "1")
    started = _spy(monkeypatch)

    upload_request.request_upload()

    ((command, kwargs),) = started
    assert command == [sys.executable, str(config.repo_file("snapshot_upload.py")), "--requested"]
    assert kwargs["start_new_session"] is True
    assert kwargs["close_fds"] is True
    assert kwargs["stdout"] == kwargs["stderr"] == kwargs["stdin"] == subprocess.DEVNULL


def test_a_failed_start_is_logged_not_raised(monkeypatch, caplog):
    monkeypatch.setenv("NBA_SHEET_REQUEST_UPLOADS", "1")
    _spy(monkeypatch, OSError("no memory"))

    upload_request.request_upload()

    assert "UPLOAD_REQUEST_START_FAILED" in caplog.text


def test_the_started_process_is_waited_for_in_the_background_so_it_leaves_no_zombie(monkeypatch):
    monkeypatch.setenv("NBA_SHEET_REQUEST_UPLOADS", "1")
    reaped = threading.Event()

    class Child:
        def wait(self):
            reaped.set()

    monkeypatch.setattr(subprocess, "Popen", lambda *_args, **_kwargs: Child())

    upload_request.request_upload()

    assert reaped.wait(10)
