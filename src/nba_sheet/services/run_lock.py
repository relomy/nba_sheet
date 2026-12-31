"""Keeps the check of the saved lineup off the notification state while a run may still change it.

A run shares the lock from before its ETR check until its notifications are done. A run with nothing
new then takes it alone, without waiting, to check the saved lineup. The OS drops it with the process.
"""

from __future__ import annotations

import fcntl
import logging
from pathlib import Path
from typing import IO, Any

from nba_sheet.services.implementations.etr.browser_login import acquire_lock

WAIT_SECONDS = 60.0  # a check holds it for a schedule read and a send; a stuck one must not stall the runs

logger = logging.getLogger(__name__)


class RunLock:
    """One run's hold on the lock file. Without a path there is nothing to guard, and every take succeeds.

    A take that fails returns False and is logged; it never raises.
    """

    def __init__(self, path: str | Path | None = None, *, wait_seconds: float = WAIT_SECONDS) -> None:
        self._path = None if path is None else Path(path)
        self._wait_seconds = wait_seconds
        self._handle: IO[Any] | None = None

    def share(self) -> bool:
        """Hold the lock beside other runs, waiting for a check that has it alone."""
        return self._take(fcntl.LOCK_SH, self._wait_seconds)

    def take_alone(self) -> bool:
        """Hold the lock with no other run holding it, or not at all: this never waits."""
        return self._take(fcntl.LOCK_EX, 0)

    def release(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None

    def _take(self, operation: int, wait_seconds: float) -> bool:
        self.release()
        if self._path is None:
            return True
        try:
            self._handle = acquire_lock(str(self._path), wait_seconds=wait_seconds, operation=operation)
        except OSError:
            logger.exception("LINEUP_RUN_LOCK_FAILED path=%s", self._path)
            return False
        if self._handle is None:
            logger.info("Lineup run lock is held by another run; no Lineup check from this one.")
        return self._handle is not None
