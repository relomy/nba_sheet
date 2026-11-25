"""Playwright fallback for ETR: log in with a headless browser and return the projections HTML.

Used by EtrProvider only when the cookie login fails. The returned HTML goes through the
same EtrParser as the requests-based response.
"""

from __future__ import annotations

import contextlib
import fcntl
from dataclasses import dataclass
from typing import IO, Any

from playwright.sync_api import sync_playwright

from nba_sheet.paths import repo_file

LOGIN_URL = "https://establishtherun.com/wp-login.php"
TIMEOUT_MS = 30_000
LOCK_PATH = str(repo_file("etr_browser_login.lock"))


class BrowserLoginError(RuntimeError):
    """Raised when the browser cannot reach the login form or login is rejected."""


@dataclass(frozen=True)
class BrowserResponse:
    """Minimal stand-in for requests.Response: EtrProvider only reads `.text`."""

    text: str


def acquire_lock(path: str) -> IO[Any] | None:
    """Take an exclusive, non-blocking lock. Returns None if another run holds it.

    The caller must close the returned file to release the lock.
    """
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def log_in(page: Any, username: str, password: str) -> None:
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    if page.locator("#user_login").count() == 0:
        raise BrowserLoginError(f"Login form not found at {page.url!r}; the site may be blocking the browser.")
    page.fill("#user_login", username)
    page.fill("#user_pass", password)
    # Wait for the submit-triggered navigation itself; checking the URL right after click()
    # can read the login page before the redirect has started.
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.click("#wp-submit")
    if "wp-login.php" in page.url:
        raise BrowserLoginError("Login failed: still on the login page. Check ETR credentials.")


def fetch_projections_html(username: str, password: str, projections_url: str, headless: bool = True) -> str:
    """Log in with Chromium and return the rendered projections page HTML."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        try:
            context = browser.new_context()
            page = context.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            log_in(page, username, password)
            page.goto(projections_url, wait_until="domcontentloaded")
            return page.content()
        finally:
            with contextlib.suppress(Exception):
                browser.close()
