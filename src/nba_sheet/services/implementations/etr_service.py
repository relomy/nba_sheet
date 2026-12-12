import logging
from collections.abc import Mapping
from typing import Any

import requests

from nba_sheet import config as app_config
from nba_sheet.services.cookie_session_service import CookieSessionService


class EtrService(CookieSessionService):
    """ETR login/session helper backed by cookie persistence."""

    COOKIE_FILE = str(app_config.etr_cookie_path())
    COOKIE_EXPIRATION = 14 * 24 * 60 * 60  # 14 days in seconds (WordPress session lifetime)

    def __init__(self, username: str, password: str, logger: logging.Logger | None = None) -> None:
        service_logger = logger or logging.getLogger("services.etr.cookie_session")
        super().__init__(logger=service_logger)
        self.login_url = "https://establishtherun.com/wp-login.php"
        self.account_url = "https://establishtherun.com/my-account/"
        self.username = username
        self.password = password

    def login(self) -> None:
        """Log in to ETR, reusing stored cookies when possible."""
        # Attempt to load cookies from file if available
        if self.load_cookies() and self.is_logged_in:
            if self.logger:
                self.logger.info("Session loaded from cookies.")
            return

        # Payload for the login form
        payload = {
            "log": self.username,
            "pwd": self.password,
            "rememberme": "forever",
            "wp-submit": "Log In",
            "redirect_to": "https://establishtherun.com/wp-admin/",
            "testcookie": "1",
        }

        # A cached login page can omit WordPress's required test cookie.
        self.session.get(self.login_url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache"})

        # Send the login request
        _ = self.session.post(self.login_url, data=payload, allow_redirects=True)
        account_response = self.session.get(self.account_url)

        # Check if login was successful by inspecting the response
        if "You are logged in to" in account_response.text:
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
