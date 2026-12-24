from __future__ import annotations

import logging
import os
import pickle
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import IO, Any

import requests
import requests.cookies

from nba_sheet.clock import Now


class CookieSessionService:
    """Base class for session-based services that persist cookies to disk."""

    COOKIE_FILE: str
    COOKIE_EXPIRATION: int
    # Jar types a saved cookie file may hold; subclasses with another HTTP client extend this.
    COOKIE_JAR_TYPES: tuple[type, ...] = (requests.cookies.RequestsCookieJar,)

    def __init__(self, logger: logging.Logger | None = None, *, now: Now) -> None:
        self.logger = logger or logging.getLogger(__name__)
        # A callable, not a value: the service outlives one login, and a cookie is stamped and aged when it is saved or loaded.
        self._now = now
        self.session: Any = self._new_session()
        self.is_logged_in = False
        self.saved_session_tried = False  # a load got as far as asking the server

    def _new_session(self) -> Any:
        """Build the HTTP session; subclasses override to change the client."""
        return requests.Session()

    # Subclasses must implement verify_login
    def verify_login(self) -> bool:  # pragma: no cover - abstract placeholder
        raise NotImplementedError

    def _cookie_file_access(self) -> AbstractContextManager:
        return nullcontext()

    def save_cookies(self) -> bool:
        """Persist session cookies with a timestamp to the configured cookie file; False when that failed."""
        try:
            self._replace_cookie_file()
            self.logger.info("Cookies saved successfully.")
        except (OSError, pickle.PickleError, TypeError, AttributeError, ValueError, RecursionError) as ex:
            self.logger.error("Failed to save cookies: %s", ex)
            return False
        return True

    def _replace_cookie_file(self) -> None:
        target = Path(self.COOKIE_FILE)
        with NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.", delete=False) as file:
            staging = Path(file.name)
            try:
                pickle.dump((self.session.cookies, self._now().timestamp()), file)
                file.close()
                with self._cookie_file_access():
                    staging.replace(target)
            finally:
                staging.unlink(missing_ok=True)

    def load_cookies(self) -> bool:
        """Load session cookies from disk, returning True when a valid login is restored."""
        try:
            saved = self._read_cookie_file()
        except OSError as ex:
            self.logger.warning("Could not read cookie file: %s", ex)
            return False
        if saved is None:
            return False
        cookies, timestamp = saved
        if self._now().timestamp() - timestamp >= self.COOKIE_EXPIRATION:
            self.logger.info("Cookies have expired.")
            return False
        self.session.cookies.update(cookies)
        self.saved_session_tried = True
        if self.verify_login():
            self.is_logged_in = True
            return True
        self._note_rejected_session(timestamp)
        return False

    def _note_rejected_session(self, saved_at: float) -> None:
        """Hook for a subclass to report why verify_login refused a saved session."""

    def _read_cookie_file(self, *, discard_invalid: bool = True) -> tuple[Any, float] | None:
        try:
            with open(self.COOKIE_FILE, "rb") as file:
                snapshot = os.fstat(file.fileno())
                if snapshot.st_size == 0:
                    self.logger.info("Cookie file is empty.")
                elif (saved := self._decode_cookie_file(file, snapshot)) is not None:
                    return saved
        except FileNotFoundError:
            return None
        if discard_invalid:
            self._remove_cookie_snapshot(snapshot)
        return None

    def _decode_cookie_file(self, file: IO[bytes], snapshot: os.stat_result) -> tuple[Any, float] | None:
        try:
            cookies, timestamp = pickle.load(file)
            if not isinstance(cookies, self.COOKIE_JAR_TYPES) or not isinstance(timestamp, float):
                raise TypeError("Invalid cookie file format.")
        except (pickle.UnpicklingError, ValueError, TypeError, EOFError, AttributeError, ImportError) as ex:
            self.logger.error("Error loading cookies: %s", ex)
            self.logger.warning("Cookie file is invalid or corrupted. It will be ignored.")
            return None
        return cookies, timestamp

    def _remove_cookie_snapshot(self, snapshot: os.stat_result) -> None:
        # A concurrent save may already have replaced this invalid snapshot.
        with self._cookie_file_access():
            path = Path(self.COOKIE_FILE)
            try:
                if os.path.samestat(path.stat(), snapshot):
                    path.unlink()
            except FileNotFoundError:
                pass
