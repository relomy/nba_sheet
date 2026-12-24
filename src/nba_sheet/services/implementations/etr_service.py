import logging
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests.cookies
from curl_cffi import CurlError
from curl_cffi import requests as curl_requests

from nba_sheet import config as app_config
from nba_sheet.clock import Now
from nba_sheet.services.cookie_session_service import CookieSessionService
from nba_sheet.services.etr_sign_ins import SignInSport, take_sign_in
from nba_sheet.services.implementations.etr.browser_login import acquire_lock
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, is_etr_url, terminal_category

# curl_cffi's base error: RequestsError, Timeout, SessionClosed, ImpersonateError and the rest derive from it.
ETR_HTTP_ERRORS = (CurlError,)
_GET_REDIRECTS = {301, 302, 303}
_REDIRECTS = _GET_REDIRECTS | {307, 308}
_MAX_REDIRECTS = 30


def _redirect_target(url: str, location: str) -> str:
    target = urljoin(url, location)
    if urlsplit(target).scheme != "https" or not is_etr_url(target):
        raise curl_requests.RequestsError("ETR redirected outside its HTTPS site.")
    return target


def _reject_repeated_post(status: int) -> None:
    """A 307 or 308 would send the credentials again, past the daily sign-in limit."""
    if status not in _GET_REDIRECTS:
        raise curl_requests.RequestsError(f"ETR asked to repeat a POST (HTTP {status}); not re-sent.")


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

    def _cookie_file_access(self):
        # Serialize replacement and invalid-file cleanup across NBA and NFL.
        # Readers open a complete snapshot without taking this lock.
        path = Path(self.COOKIE_FILE)
        if not path.parent.is_dir():
            return super()._cookie_file_access()
        lock = acquire_lock(f"{path}.lock", wait_seconds=0.1)
        if lock is None:
            raise OSError("ETR cookie file lock held")
        return lock

    def __init__(self, username: str, password: str, logger: logging.Logger | None = None, *, now: Now) -> None:
        service_logger = logger or logging.getLogger("services.etr.cookie_session")
        super().__init__(logger=service_logger, now=now)  # a callable: the cookie jar is aged as time passes
        self.login_url = "https://establishtherun.com/wp-login.php"
        self.account_url = "https://establishtherun.com/my-account/"
        self.username = username
        self.password = password
        self.login_attempted = False
        self.challenged = False  # Cloudflare challenged the latest response
        self.sign_in_sport: SignInSport = "nba"  # whose share of the daily limit the next sign-in uses
        self.sign_in_capped = False  # the last login was stopped by that limit
        self.sign_in_counted = False  # the last login went past the saved session to a counted sign-in
        self.terminal_failure: EtrPageCategory | None = None
        self._terminal_response: curl_requests.Response | None = None

    @property
    def account_blocked(self) -> bool:
        return self.terminal_failure is EtrPageCategory.ACCOUNT_BLOCKED

    def _stop_on(self, response: curl_requests.Response) -> bool:
        self.challenged = getattr(response, "headers", {}).get("cf-mitigated") == "challenge"
        category = terminal_category(getattr(response, "status_code", 200), response.text)
        if category is None:
            return False
        self.terminal_failure = category
        self._terminal_response = response
        self.is_logged_in = False
        return True

    def _request(
        self,
        url: str,
        *,
        post: bool = False,
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> curl_requests.Response:
        """Check each response before following its Location."""
        for _ in range(_MAX_REDIRECTS + 1):
            response = (
                self.session.post(url, data=data, allow_redirects=False)
                if post
                else self.session.get(url, headers=headers, allow_redirects=False)
            )
            if self._stop_on(response):
                return response
            status = getattr(response, "status_code", 200)
            if status not in _REDIRECTS or not (location := response.headers.get("location")):
                return response
            url = _redirect_target(url, location)
            if post:
                _reject_repeated_post(status)
                post = False
        raise curl_requests.RequestsError("ETR exceeded the redirect limit.")

    def login(self) -> None:
        """Log in to ETR, reusing stored cookies when possible."""
        self.login_attempted = True
        self.sign_in_capped = self.sign_in_counted = False
        if self.terminal_failure is not None:
            return
        # Attempt to load cookies from file if available
        if self.load_cookies():
            self.logger.info("Session loaded from cookies.")
            return
        if self.terminal_failure is not None:  # verifying loaded cookies detected a terminal response
            return

        if self._submit_credentials():
            self.is_logged_in = True
            self.save_cookies()
            self.logger.info("Logged in successfully.")
        else:
            self.logger.warning("Login failed.")

    def _submit_credentials(self) -> bool:
        if not take_sign_in(self.sign_in_sport, self._now()):
            self.sign_in_capped = True
            return False
        self.sign_in_counted = True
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
        self._request(self.login_url, headers={"Cache-Control": "no-cache", "Pragma": "no-cache"})
        if self.terminal_failure is not None:
            return False

        # Send the login request
        self._request(self.login_url, post=True, data=payload)
        if self.terminal_failure is not None:
            return False
        return self.verify_login()

    def verify_login(self) -> bool:
        """Verify the current session by requesting the account page."""
        # Check if the current session is logged in by requesting the account page
        if self.terminal_failure is not None:
            return False
        account_response = self._request(self.account_url)
        return self.terminal_failure is None and "You are logged in to" in account_response.text

    def get(self, url: str) -> curl_requests.Response:
        """Perform a GET request with the stored session."""
        # Perform a GET request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        if self._terminal_response is not None:
            return self._terminal_response
        return self._request(url)

    def post(self, url: str, data: dict[str, str] | None = None) -> curl_requests.Response:
        """Perform a POST request with the stored session."""
        # Perform a POST request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        if self._terminal_response is not None:
            return self._terminal_response
        return self._request(url, post=True, data=data)
