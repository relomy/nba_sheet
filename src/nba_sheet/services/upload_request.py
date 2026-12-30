"""Ask for an upload without waiting for it: start the uploader command as a detached process."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading

from nba_sheet import config as app_config

logger = logging.getLogger(__name__)

ENABLED_VARIABLE = "NBA_SHEET_REQUEST_UPLOADS"
_ON = {"1", "true", "yes", "on"}


def request_upload() -> None:
    """Start ``snapshot_upload.py --requested`` in its own session; do nothing unless the setting is on.

    The new process shares no files, locks or output with this one. A failed start is logged and swallowed.
    """
    if os.getenv(ENABLED_VARIABLE, "").strip().lower() not in _ON:
        return
    try:
        child = subprocess.Popen(
            [sys.executable, str(app_config.repo_file("snapshot_upload.py")), "--requested"],
            cwd=app_config.repo_file("."),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except Exception:
        logger.exception("UPLOAD_REQUEST_START_FAILED")
        return
    # Reap the child when it ends, so a long-lived scheduler keeps no zombie; this never delays the caller.
    threading.Thread(target=child.wait, daemon=True).start()
