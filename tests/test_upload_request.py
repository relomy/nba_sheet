"""The real request starts a detached uploader only when the setting is on, and a failed start is only logged."""

import subprocess
import sys
import threading
import types

import pytest

from nba_sheet import config
from nba_sheet.services import upload_request


@pytest.fixture(autouse=True)
def logs(monkeypatch, tmp_path):
    path = tmp_path / "logs"
    monkeypatch.setenv("NBA_SHEET_LOG_DIR", str(path))
    return path


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv("NBA_SHEET_REQUEST_UPLOADS", "1")


def _fake_start(error=None, on_start=None):
    started = []

    def start(command, **kwargs):
        if error:
            raise error
        if on_start:
            on_start(kwargs)
        started.append((command, kwargs))
        return types.SimpleNamespace(wait=lambda: 0)

    return start, started


@pytest.mark.parametrize("value", [None, "", "0", "false", "no"], ids=["unset", "empty", "0", "false", "no"])
def test_off_unless_the_setting_is_on(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("NBA_SHEET_REQUEST_UPLOADS", raising=False)
    else:
        monkeypatch.setenv("NBA_SHEET_REQUEST_UPLOADS", value)
    start, started = _fake_start()

    upload_request.request_upload(start)

    assert started == []


@pytest.mark.usefixtures("enabled")
def test_on_starts_a_detached_requested_upload():
    start, started = _fake_start()

    upload_request.request_upload(start)

    ((command, kwargs),) = started
    assert command == [sys.executable, str(config.repo_file("snapshot_upload.py")), "--requested"]
    assert kwargs["start_new_session"] is True
    assert kwargs["close_fds"] is True
    assert kwargs["stdout"] == kwargs["stdin"] == subprocess.DEVNULL


@pytest.mark.usefixtures("enabled")
def test_the_uploads_errors_are_appended_to_the_uploader_log(logs):
    logs.mkdir()
    (logs / "snapshot_upload.log").write_bytes(b"earlier\n")

    def child_fails(kwargs):
        kwargs["stderr"].write(b"ImportError\n")

    start, started = _fake_start(on_start=child_fails)

    upload_request.request_upload(start)

    ((_, kwargs),) = started
    assert kwargs["stderr"].closed
    assert (logs / "snapshot_upload.log").read_bytes() == b"earlier\nImportError\n"


@pytest.mark.usefixtures("enabled")
def test_an_unopenable_log_is_logged_and_the_upload_still_starts(logs, caplog):
    logs.write_bytes(b"a file where the folder should be")
    start, started = _fake_start()

    upload_request.request_upload(start)

    ((_, kwargs),) = started
    assert kwargs["stderr"] == subprocess.DEVNULL
    assert "UPLOAD_REQUEST_LOG_UNAVAILABLE" in caplog.messages


@pytest.mark.usefixtures("enabled")
def test_a_failed_start_is_logged_not_raised(caplog):
    start, _ = _fake_start(OSError("no memory"))

    upload_request.request_upload(start)

    assert "UPLOAD_REQUEST_START_FAILED" in caplog.messages


@pytest.mark.usefixtures("enabled")
def test_the_request_returns_before_the_child_ends_and_a_daemon_thread_reaps_it():
    release = threading.Event()
    waiting = threading.Event()
    waiters = []
    returned = threading.Event()

    class Child:
        def wait(self):
            waiters.append(threading.current_thread())
            waiting.set()
            release.wait(10)

    def request():
        upload_request.request_upload(lambda *_args, **_kwargs: Child())
        returned.set()

    caller = threading.Thread(target=request, daemon=True)
    caller.start()
    try:
        assert returned.wait(5)
        assert waiting.wait(5)
        assert waiters[0].daemon
    finally:
        release.set()
        caller.join(10)
