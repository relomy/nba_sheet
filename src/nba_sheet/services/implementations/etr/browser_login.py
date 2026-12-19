"""Playwright fallback for ETR: log in with a browser and return the projections HTML.

Used by EtrProvider when requests cannot supply projections. The HTML goes through the
same EtrParser as the requests-based response.

The browser runs headed by default, because ETR blocked headless Chromium on the Pi.
Set ETR_HEADLESS=1 to run headless.
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Request, Response, sync_playwright

from nba_sheet.paths import repo_file
from nba_sheet.services.implementations.etr.classifier import (
    ERROR_CATEGORY,
    EtrPageCategory,
    is_etr_url,
    terminal_category,
)

LOGIN_URL = "https://establishtherun.com/wp-login.php"
ACCOUNT_URL = "https://establishtherun.com/my-account/"
TIMEOUT_MS = 30_000
LOCK_PATH = str(repo_file("etr_browser_login.lock"))
DEBUG_SCREENSHOT_PATH = str(repo_file("etr_login_debug.png"))
PROFILE_DIR = str(repo_file("etr_browser_profile"))

logger = logging.getLogger(__name__)


class BrowserLoginError(RuntimeError):
    """Raised when the browser cannot reach the login form or login is rejected."""


class EtrAccountBlockedError(BrowserLoginError):
    """Raised when ETR shows the "unusually high activity" account page."""


class EtrRateLimitedError(BrowserLoginError):
    """Raised when an ETR navigation returns HTTP 429."""


def browser_failure_category(exc: Exception) -> str:
    """Map a browser exception to a failure category name; unknown exceptions are `error`."""
    if isinstance(exc, EtrAccountBlockedError):
        return EtrPageCategory.ACCOUNT_BLOCKED.value
    if isinstance(exc, EtrRateLimitedError):
        return EtrPageCategory.RATE_LIMITED.value
    if isinstance(exc, BrowserLoginError):
        return EtrPageCategory.SIGN_IN_REQUIRED.value
    return ERROR_CATEGORY


def _check_terminal(response: Any, html: str, where: str) -> None:
    _raise_terminal(terminal_category(getattr(response, "status", 200), html), where)


def _raise_terminal(category: EtrPageCategory | None, where: str) -> None:
    if category is EtrPageCategory.RATE_LIMITED:
        raise EtrRateLimitedError(f"ETR returned HTTP 429 at {where}.")
    if category is EtrPageCategory.ACCOUNT_BLOCKED:
        raise EtrAccountBlockedError(f"ETR account blocked page seen at {where}.")


class _BrowserResponseGuard:
    """Keep the first terminal ETR response, including responses outside the main document."""

    def __init__(self, page: Any) -> None:
        self._category: EtrPageCategory | None = None
        page.on("response", self._on_response)
        page.on("requestfinished", self._on_request_finished)

    def _on_response(self, response: Response) -> None:
        if self._category is None and is_etr_url(response.url):
            self._category = terminal_category(response.status, "")

    def _on_request_finished(self, request: Request) -> None:
        if self._category is not None or not is_etr_url(request.url):
            return
        response = request.response()
        if response is not None and "text/html" in response.headers.get("content-type", "").lower():
            with contextlib.suppress(PlaywrightError):  # Chromium may discard a completed response body
                category = terminal_category(response.status, response.text())
                self._category = self._category or category

    def check(self) -> None:
        _raise_terminal(self._category, "browser response")


@dataclass(frozen=True)
class BrowserResponse:
    """Minimal stand-in for requests.Response: EtrProvider only reads `.text`."""

    text: str


def acquire_lock(path: str) -> IO[Any] | None:
    """Take an exclusive, non-blocking lock. Returns None if another run holds it.

    The caller must close the returned file to release the lock.
    """
    with contextlib.ExitStack() as stack:
        handle = stack.enter_context(open(path, "w"))
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None  # the stack closes the handle
        stack.pop_all()  # locked: hand the open file to the caller
        return handle


def _save_debug_screenshot(page: Any) -> str:
    try:
        page.screenshot(path=DEBUG_SCREENSHOT_PATH)
        return DEBUG_SCREENSHOT_PATH
    except (PlaywrightError, OSError) as exc:  # the screenshot is diagnostics only
        return f"(screenshot failed: {exc})"


def log_in(page: Any, username: str, password: str, *, guard: _BrowserResponseGuard | None = None) -> None:
    guard = guard or _BrowserResponseGuard(page)
    response = page.goto(LOGIN_URL, wait_until="domcontentloaded")
    guard.check()
    _check_terminal(response, page.content(), "login form")
    logger.info("Browser login page loaded: url=%s title=%r", page.url, page.title())
    if page.locator("#user_login").count() == 0:
        screenshot = _save_debug_screenshot(page)
        raise BrowserLoginError(
            f"Login form not found: url={page.url!r} title={page.title()!r} screenshot={screenshot}. "
            "The site may be blocking the browser."
        )
    page.fill("#user_login", username)
    page.fill("#user_pass", password)
    # Wait for the submit-triggered navigation itself; checking the URL right after click()
    # can read the login page before the redirect has started.
    with page.expect_navigation(wait_until="domcontentloaded") as navigation:
        guard.check()
        page.click("#wp-submit")
    guard.check()
    _check_terminal(getattr(navigation, "value", None), page.content(), "post-login page")
    if "wp-login.php" in page.url:
        screenshot = _save_debug_screenshot(page)
        raise BrowserLoginError(
            f"Login failed: still on the login page: url={page.url!r} title={page.title()!r} "
            f"screenshot={screenshot}. Check ETR credentials."
        )
    logger.info("Browser login succeeded: url=%s", page.url)


def _account_logged_in(page: Any, guard: _BrowserResponseGuard) -> bool:
    """Check login state on the account page; the projections page loads for logged-out visitors too."""
    response = page.goto(ACCOUNT_URL, wait_until="domcontentloaded")
    guard.check()
    html = page.content()
    _check_terminal(response, html, "account check")
    return "You are logged in to" in html


def _load_projections(
    page: Any, username: str, password: str, projections_url: str, *, debug_html_path: Path | None = None
) -> str:
    """Return the projections HTML, logging in first only if the browser is not logged in."""
    guard = _BrowserResponseGuard(page)
    try:
        return _navigate_to_projections(page, username, password, projections_url, guard, debug_html_path)
    except PlaywrightError:
        guard.check()  # a terminal network response can also abort the navigation
        raise


def _navigate_to_projections(
    page: Any,
    username: str,
    password: str,
    projections_url: str,
    guard: _BrowserResponseGuard,
    debug_html_path: Path | None,
) -> str:
    if _account_logged_in(page, guard):
        logger.info("Reusing saved browser session.")
    else:
        log_in(page, username, password, guard=guard)
    guard.check()
    response = page.goto(projections_url, wait_until="domcontentloaded")
    html = page.content()
    if debug_html_path is not None:
        debug_html_path.write_text(html, encoding="utf-8")
    guard.check()
    _check_terminal(response, html, "projections page")
    return html


def fetch_projections_html(
    username: str,
    password: str,
    projections_url: str,
    headless: bool | None = None,
    *,
    debug_html_path: Path | None = None,
) -> str:
    """Return the rendered projections page HTML using a persistent browser profile.

    The profile keeps WordPress cookies between runs, so login is only needed when the
    saved session has expired. headless=None reads ETR_HEADLESS: "1" means headless.
    """
    if headless is None:
        headless = os.environ.get("ETR_HEADLESS") == "1"
    logger.info("Starting browser (%s), profile %s.", "headless" if headless else "headed", PROFILE_DIR)
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(PROFILE_DIR, headless=headless)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            return _load_projections(page, username, password, projections_url, debug_html_path=debug_html_path)
        finally:
            with contextlib.suppress(Exception):
                context.close()
