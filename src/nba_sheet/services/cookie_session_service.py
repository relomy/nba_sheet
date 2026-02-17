from __future__ import annotations

import logging
import os
import pickle
import time
from typing import Optional

import requests
import requests.cookies


class CookieSessionService:
    """Base class for session-based services that persist cookies to disk."""
    COOKIE_FILE: str
    COOKIE_EXPIRATION: int

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.session = requests.Session()
        self.is_logged_in = False

    # Subclasses must implement verify_login
    def verify_login(self) -> bool:  # pragma: no cover - abstract placeholder
        raise NotImplementedError

    def save_cookies(self) -> None:
        """Persist session cookies with a timestamp to the configured cookie file."""
        try:
            with open(self.COOKIE_FILE, "wb") as fp:
                pickle.dump((self.session.cookies, time.time()), fp)
            self.logger.info("Cookies saved successfully.")
        except Exception as ex:  # pragma: no cover
            self.logger.error("Failed to save cookies: %s", ex)

    def load_cookies(self) -> bool:
        """Load session cookies from disk, returning True when a valid login is restored."""
        if os.path.exists(self.COOKIE_FILE):
            if os.path.getsize(self.COOKIE_FILE) == 0:
                self.logger.info("Cookie file is empty. Deleting it.")
                os.remove(self.COOKIE_FILE)
                return False

            try:
                with open(self.COOKIE_FILE, "rb") as fp:
                    cookies, timestamp = pickle.load(fp)

                if not isinstance(cookies, requests.cookies.RequestsCookieJar) or not isinstance(
                    timestamp, float
                ):
                    raise ValueError("Invalid cookie file format.")

                if time.time() - timestamp < self.COOKIE_EXPIRATION:
                    self.session.cookies.update(cookies)
                    if self.verify_login():
                        self.is_logged_in = True
                        return True
                else:
                    self.logger.info("Cookies have expired.")
            except (pickle.UnpicklingError, ValueError, EOFError) as ex:
                self.logger.error("Error loading cookies: %s", ex)
                self.logger.warning("Cookie file is invalid or corrupted. It will be ignored.")
                os.remove(self.COOKIE_FILE)
        return False
