"""Ask for an upload without waiting for it: start the uploader command as a detached process."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from typing import IO, Protocol

from dfs_common.config import parse_bool

from nba_sheet import config as app_config

logger = logging.getLogger(__name__)

ENABLED_VARIABLE = "NBA_SHEET_REQUEST_UPLOADS"


class _Child(Protocol):
    """The one thing done with the started process."""

    def wait(self) -> object: ...


def _open_error_log() -> IO[bytes] | None:
    """The uploader's log, opened for append; None when it can't be, which never stops the upload."""
    try:
        path = app_config.logs_dir_path() / "snapshot_upload.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.open("ab")
    except Exception:
        logger.exception("UPLOAD_REQUEST_LOG_UNAVAILABLE")
        return None


def request_upload(start: Callable[..., _Child] = subprocess.Popen) -> None:
    """Start ``snapshot_upload.py --requested`` in its own session; do nothing unless the setting is on.

    The new process shares no locks with this one. Its errors are appended to ``snapshot_upload.log`` in the logs
    folder, and its other output is dropped. A failed start is logged and swallowed.
    """
    if not parse_bool(os.getenv(ENABLED_VARIABLE, "")):
        return
    error_log = None
    try:
        error_log = _open_error_log()
        child = start(
            [sys.executable, str(app_config.repo_file("snapshot_upload.py")), "--requested"],
            cwd=app_config.repo_file("."),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=error_log or subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except Exception:
        logger.exception("UPLOAD_REQUEST_START_FAILED")
        return
    finally:
        if error_log:
            error_log.close()  # the child keeps its own copy
    # Reap the child when it ends, so a long-lived scheduler keeps no zombie; this never delays the caller.
    threading.Thread(target=child.wait, daemon=True).start()
