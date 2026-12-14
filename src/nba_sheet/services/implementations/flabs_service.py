import logging
from collections.abc import Mapping
from typing import Any

import requests

from nba_sheet import config as app_config
from nba_sheet.clock import Now
from nba_sheet.services.cookie_session_service import CookieSessionService


class FlabsService(CookieSessionService):
    """FantasyLabs login/session helper backed by cookie persistence."""

    COOKIE_FILE = str(app_config.flabs_cookie_path())
    COOKIE_EXPIRATION = 24 * 60 * 60  # 24 hours in seconds

    def __init__(self, username: str, password: str, logger: logging.Logger | None = None, *, now: Now) -> None:
        service_logger = logger or logging.getLogger("services.flabs.cookie_session")
        super().__init__(logger=service_logger, now=now)  # a callable: the cookie jar is aged as time passes
        self.login_url = "https://www.fantasylabs.com/token/?afmc="
        self.account_url = "https://www.fantasylabs.com/subscription/my-account/"
        self.username = username
        self.password = password

    def login(self) -> None:
        """Log in to FantasyLabs, reusing stored cookies when possible."""
        # Attempt to load cookies from file if available
        if self.load_cookies() and self.is_logged_in:
            if self.logger:
                self.logger.info("Session loaded from cookies.")
            return

        # Payload for the login form
        payload = {
            "username": self.username,
            "password": self.password,
            "grant_type": "password",
        }

        # Send the login request
        _ = self.session.post(self.login_url, data=payload, allow_redirects=True)
        account_response = self.session.get(self.account_url)

        # Check if login was successful by inspecting the response
        if self.username in account_response.text:
            self.is_logged_in = True
            self.save_cookies()  # Save cookies after successful login
            self.logger.info("Logged in successfully.")
        else:
            self.logger.warning("Login failed.")

    def verify_login(self) -> bool:
        """Verify the current session by requesting the account page."""
        # Check if the current session is logged in by requesting the account page
        account_response = self.session.get(self.account_url)
        return "You are logged in to" in account_response.text

    def get(self, url: str) -> requests.Response:
        """Perform a GET request with the stored session."""
        # Perform a GET request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        response = self.session.get(url)
        return response

    def post(self, url: str, data: Mapping[str, Any] | None = None) -> requests.Response:
        """Perform a POST request with the stored session."""
        # Perform a POST request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        response = self.session.post(url, data=data)
        return response
