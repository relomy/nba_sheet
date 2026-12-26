"""ETR NFL attempt storage and locks: which windows were attempted, and who may fetch or publish."""

from __future__ import annotations

import fcntl
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.implementations.etr import browser_login


@dataclass(frozen=True)
class NflState:
    """NFL attempt storage and locks for browser exclusion and sheet publication."""

    cooldown_path: Path
    browser_lock_path: str
    write_saved: Callable[[str | Path, str], None] = atomic_write_text

    def _claim_path(self, source: str) -> Path:
        # Mini's windows overlap Main's and Showdown's, so each kind keeps its own latest claim.
        return self.cooldown_path.with_suffix(".nfl-mini-window.txt" if source == "Mini" else ".nfl-window.txt")

    def window_claimed(self, window: str, source: str = "Main") -> bool:
        try:
            return self._claim_path(source).read_text(encoding="utf-8") >= window
        except FileNotFoundError:
            return False

    def claim_window(self, window: str, source: str = "Main") -> bool:
        """Save the attempt before contacting ETR while holding the NFL attempt lock."""
        if self.window_claimed(window, source):
            return False
        path = self._claim_path(source)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, window)
        return True

    def browser_lock(self):
        return browser_login.acquire_lock(self.browser_lock_path)

    def attempt_lock(self):
        self.cooldown_path.parent.mkdir(parents=True, exist_ok=True)
        return browser_login.acquire_lock(str(self.cooldown_path.with_suffix(".nfl-attempt.lock")))

    @contextmanager
    def publication_lock(self):
        path = self.cooldown_path.with_suffix(".nfl-publish.lock")
        with path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield
