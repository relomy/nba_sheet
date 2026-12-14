import logging
from collections.abc import Callable
from datetime import datetime

import requests.cookies
from curl_cffi import CurlError
from curl_cffi import requests as curl_requests

from nba_sheet import config as app_config
from nba_sheet.services.cookie_session_service import CookieSessionService
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, classify_etr_page

# curl_cffi's base error: RequestsError, Timeout, SessionClosed, ImpersonateError and the rest derive from it.
ETR_HTTP_ERRORS = (CurlError,)


class EtrService(CookieSessionService):
    """ETR login/session helper backed by cookie persistence."""

    COOKIE_FILE = str(app_config.etr_cookie_path())
    COOKIE_EXPIRATION = 14 * 24 * 60 * 60  # 14 days in seconds (WordPress session lifetime)
    # Cloudflare challenges python-requests' TLS/HTTP fingerprint, so ETR uses a Chrome-impersonating client.
    # A pickle written by the old requests-based code (a RequestsCookieJar) still loads into it.
    COOKIE_JAR_TYPES = (curl_requests.Cookies, requests.cookies.RequestsCookieJar)
    session: curl_requests.Session

    def _new_session(self) -> curl_requests.Session:
        return curl_requests.Session(impersonate="chrome")

    def __init__(
        self, username: str, password: str, logger: logging.Logger | None = None, *, now: Callable[[], datetime]
    ) -> None:
        service_logger = logger or logging.getLogger("services.etr.cookie_session")
        super().__init__(logger=service_logger, now=now)
        self.login_url = "https://establishtherun.com/wp-login.php"
        self.account_url = "https://establishtherun.com/my-account/"
        self.username = username
        self.password = password
        self.account_blocked = False  # an HTTP response showed ETR's "unusually high activity" page

    def _note_page(self, text: str) -> None:
        if classify_etr_page(text) is EtrPageCategory.ACCOUNT_BLOCKED:
            self.account_blocked = True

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
        login_page = self.session.get(self.login_url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache"})
        self._note_page(login_page.text)

        # Send the login request
        posted = self.session.post(self.login_url, data=payload, allow_redirects=True)
        self._note_page(posted.text)
        account_response = self.session.get(self.account_url)
        self._note_page(account_response.text)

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
        self._note_page(account_response.text)
        return "You are logged in to" in account_response.text

    def get(self, url: str) -> curl_requests.Response:
        """Perform a GET request with the stored session."""
        # Perform a GET request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        response = self.session.get(url)
        return response

    def post(self, url: str, data: dict[str, str] | None = None) -> curl_requests.Response:
        """Perform a POST request with the stored session."""
        # Perform a POST request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        response = self.session.post(url, data=data)
        return response
