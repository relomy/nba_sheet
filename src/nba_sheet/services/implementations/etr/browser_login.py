"""Playwright fallback for ETR: log in with a browser and return the projections HTML.

Used by EtrProvider only when the cookie login fails. The returned HTML goes through the
same EtrParser as the requests-based response.

The browser runs headed by default, because ETR blocked headless Chromium on the Pi.
Set ETR_HEADLESS=1 to run headless.
"""

from __future__ import annotations

import contextlib
import fcntl
import logging
import os
import shutil
from dataclasses import dataclass
from typing import IO, Any

from playwright.sync_api import sync_playwright

from nba_sheet.paths import repo_file

LOGIN_URL = "https://establishtherun.com/wp-login.php"
ACCOUNT_URL = "https://establishtherun.com/my-account/"
TIMEOUT_MS = 30_000
LOCK_PATH = str(repo_file("etr_browser_login.lock"))
DEBUG_SCREENSHOT_PATH = str(repo_file("etr_login_debug.png"))
DEBUG_HTML_PATH = str(repo_file("etr_projections_debug.html"))
PROFILE_DIR = str(repo_file("etr_browser_profile"))

logger = logging.getLogger(__name__)


class BrowserLoginError(RuntimeError):
    """Raised when the browser cannot reach the login form or login is rejected."""


class SavedSessionError(BrowserLoginError):
    """A reused browser session loaded the page without projection data."""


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


def _save_debug_screenshot(page: Any) -> str:
    try:
        page.screenshot(path=DEBUG_SCREENSHOT_PATH)
        return DEBUG_SCREENSHOT_PATH
    except Exception as exc:  # the screenshot is diagnostics only
        return f"(screenshot failed: {exc})"


def _save_projections_debug_html(html: str) -> None:
    """Keep the last browser-rendered projections page for inspection (overwritten each run)."""
    try:
        with open(DEBUG_HTML_PATH, "w", encoding="utf-8") as fp:
            fp.write(html)
        logger.info("Saved browser projections HTML (%d chars) to %s", len(html), DEBUG_HTML_PATH)
    except OSError as exc:
        logger.warning("Could not save browser projections HTML: %s", exc)


def log_in(page: Any, username: str, password: str) -> None:
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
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
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.click("#wp-submit")
    if "wp-login.php" in page.url:
        screenshot = _save_debug_screenshot(page)
        raise BrowserLoginError(
            f"Login failed: still on the login page: url={page.url!r} title={page.title()!r} "
            f"screenshot={screenshot}. Check ETR credentials."
        )
    logger.info("Browser login succeeded: url=%s", page.url)


def _needs_login(page: Any) -> bool:
    return "wp-login.php" in page.url or page.locator("#user_login").count() > 0


def _has_projection_data(html: str) -> bool:
    return "PROJECTION_DATASET_" in html or "nba-dfs-projections" in html


def _load_projections(page: Any, username: str, password: str, projections_url: str) -> str:
    """Return the projections HTML, logging in first only if the saved session is missing or expired."""
    page.goto(projections_url, wait_until="domcontentloaded")
    if _needs_login(page):
        log_in(page, username, password)
        page.goto(projections_url, wait_until="domcontentloaded")
        html = page.content()
    else:
        logger.info("Reusing saved browser session.")
        # The login that worked from scratch went through the account page first.
        page.goto(ACCOUNT_URL, wait_until="domcontentloaded")
        page.goto(projections_url, wait_until="domcontentloaded")
        html = page.content()
        if not _has_projection_data(html):
            raise SavedSessionError("Saved session loaded the projections page without data.")
    _save_projections_debug_html(html)
    return html


def fetch_projections_html(username: str, password: str, projections_url: str, headless: bool | None = None) -> str:
    """Return the rendered projections page HTML using a persistent browser profile.

    The profile keeps WordPress cookies between runs, so login is only needed when the
    saved session has expired. headless=None reads ETR_HEADLESS: "1" means headless.
    """
    if headless is None:
        headless = os.environ.get("ETR_HEADLESS") == "1"
    logger.info("Starting browser (%s), profile %s.", "headless" if headless else "headed", PROFILE_DIR)
    stale = False
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(PROFILE_DIR, headless=headless)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            return _load_projections(page, username, password, projections_url)
        except SavedSessionError as exc:
            stale = True
            raise BrowserLoginError(f"{exc} Cleared the saved profile; the next run will log in again.") from exc
        finally:
            with contextlib.suppress(Exception):
                context.close()
            if stale:
                shutil.rmtree(PROFILE_DIR, ignore_errors=True)
