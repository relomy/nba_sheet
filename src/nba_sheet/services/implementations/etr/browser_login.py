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
from datetime import UTC
from functools import partial
from pathlib import Path
from time import monotonic, sleep
from typing import IO, Any

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from nba_sheet import clock
from nba_sheet.paths import repo_file
from nba_sheet.services.etr_sign_ins import take_sign_in
from nba_sheet.services.implementations.etr.browser_network import BrowserNetworkGuard
from nba_sheet.services.implementations.etr.classifier import (
    ERROR_CATEGORY,
    EtrPageCategory,
    is_etr_url,
    terminal_category,
)
from nba_sheet.services.implementations.etr.session_cookies import (
    SharedSession,
    keep_browser_session,
    start_browser_session,
)

LOGIN_URL = "https://establishtherun.com/wp-login.php"
ACCOUNT_URL = "https://establishtherun.com/my-account/"
TIMEOUT_MS = 30_000
LOCK_PATH = str(repo_file("etr_browser_login.lock"))
DEBUG_SCREENSHOT_PATH = str(repo_file("etr_login_debug.png"))
PROFILE_DIR = str(repo_file("etr_browser_profile"))

logger = logging.getLogger(__name__)
_now = partial(clock.now, UTC)


class BrowserLoginError(RuntimeError):
    """Raised when the browser cannot reach the login form or login is rejected."""


class EtrAccountBlockedError(BrowserLoginError):
    """Raised when ETR shows the "unusually high activity" account page."""


class EtrRateLimitedError(BrowserLoginError):
    """Raised when an ETR navigation returns HTTP 429."""


class EtrLockedOutError(BrowserLoginError):
    """Raised when ETR says the account or address is temporarily locked out."""


class EtrSignInCappedError(BrowserLoginError):
    """Raised instead of submitting credentials when the day's sign-in limit is reached."""


def browser_failure_category(exc: Exception) -> str:
    """Map a browser exception to a failure category name; unknown exceptions are `error`."""
    for kind, category in _FAILURE_CATEGORIES:
        if isinstance(exc, kind):
            return category.value
    return ERROR_CATEGORY


def _check_terminal(response: Any, html: str, where: str) -> None:
    _raise_terminal(terminal_category(getattr(response, "status", 200), html), where)


def _raise_terminal(category: EtrPageCategory | None, where: str) -> None:
    if category is EtrPageCategory.RATE_LIMITED:
        raise EtrRateLimitedError(f"ETR returned HTTP 429 at {where}.")
    if category is EtrPageCategory.LOCKED_OUT:
        raise EtrLockedOutError(f"ETR lockout page seen at {where}.")
    if category is EtrPageCategory.ACCOUNT_BLOCKED:
        raise EtrAccountBlockedError(f"ETR account blocked page seen at {where}.")


class EtrResponseUnreadableError(BrowserLoginError):
    """The browser could not establish that an ETR response was safe to continue past."""


def _check_network(guard: BrowserNetworkGuard | None) -> None:
    if guard is not None:
        _raise_terminal(guard.category, "browser response")
        if guard.error is not None:
            raise EtrResponseUnreadableError(guard.error)


# First match wins, so every subclass comes before BrowserLoginError.
_FAILURE_CATEGORIES = (
    (EtrAccountBlockedError, EtrPageCategory.ACCOUNT_BLOCKED),
    (EtrRateLimitedError, EtrPageCategory.RATE_LIMITED),
    (EtrLockedOutError, EtrPageCategory.LOCKED_OUT),
    (EtrSignInCappedError, EtrPageCategory.SIGN_IN_CAPPED),
    (EtrResponseUnreadableError, EtrPageCategory.RESPONSE_UNINSPECTABLE),
    (BrowserLoginError, EtrPageCategory.SIGN_IN_REQUIRED),
)


@dataclass(frozen=True)
class BrowserResponse:
    """Minimal stand-in for requests.Response: EtrProvider only reads `.text`."""

    text: str


def acquire_lock(path: str, *, wait_seconds: float = 0, operation: int = fcntl.LOCK_EX) -> IO[Any] | None:
    """Take a lock, exclusive unless ``operation`` says shared. Returns None if still held after the wait budget.

    The caller must close the returned file to release the lock.
    """
    with contextlib.ExitStack() as stack:
        handle = stack.enter_context(open(path, "w"))
        deadline = monotonic() + wait_seconds
        while True:
            try:
                fcntl.flock(handle, operation | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return None  # the stack closes the handle
                sleep(min(0.05, remaining))
        stack.pop_all()  # locked: hand the open file to the caller
        return handle


def _save_debug_screenshot(page: Any) -> str:
    try:
        page.screenshot(path=DEBUG_SCREENSHOT_PATH)
        return DEBUG_SCREENSHOT_PATH
    except (PlaywrightError, OSError) as exc:  # the screenshot is diagnostics only
        return f"(screenshot failed: {exc})"


def log_in(page: Any, username: str, password: str, *, guard: BrowserNetworkGuard | None = None) -> None:
    if not take_sign_in("nba", _now()):  # only NBA and the diagnostics use the browser
        raise EtrSignInCappedError("The daily ETR sign-in limit is reached.")
    response = page.goto(LOGIN_URL, wait_until="load")
    _check_network(guard)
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
    if page.locator("#rememberme").count():  # unticked, WordPress drops the login when the browser closes
        page.check("#rememberme")
    # Wait for the submit-triggered navigation itself; checking the URL right after click()
    # can read the login page before the redirect has started.
    with page.expect_navigation(wait_until="load") as navigation:
        _check_network(guard)
        page.click("#wp-submit")
    _check_network(guard)
    _check_terminal(getattr(navigation, "value", None), page.content(), "post-login page")
    if "wp-login.php" in page.url:
        screenshot = _save_debug_screenshot(page)
        raise BrowserLoginError(
            f"Login failed: still on the login page: url={page.url!r} title={page.title()!r} "
            f"screenshot={screenshot}. Check ETR credentials."
        )
    logger.info("Browser login succeeded: url=%s", page.url)


def _account_logged_in(page: Any, guard: BrowserNetworkGuard | None) -> bool:
    """Check login state on the account page; the projections page loads for logged-out visitors too."""
    response = page.goto(ACCOUNT_URL, wait_until="load")
    _check_network(guard)
    html = page.content()
    _check_terminal(response, html, "account check")
    return "You are logged in to" in html


def _navigate_to_projections(
    page: Any,
    username: str,
    password: str,
    projections_url: str,
    guard: BrowserNetworkGuard | None,
    debug_html_path: Path | None,
    *,
    keep_in: SharedSession | None,
) -> str:
    if _account_logged_in(page, guard):
        logger.info("Reusing saved browser session.")
    else:
        log_in(page, username, password, guard=guard)
        if keep_in is not None:
            keep_browser_session(page.context, keep_in)
    _check_network(guard)
    response = page.goto(projections_url, wait_until="load")
    html = page.content()
    if debug_html_path is not None:
        debug_html_path.write_text(html, encoding="utf-8")
    _check_network(guard)
    _check_terminal(response, html, "projections page")
    return html


def fetch_projections_html(
    username: str,
    password: str,
    projections_url: str,
    headless: bool | None = None,
    *,
    debug_html_path: Path | None = None,
    session: SharedSession | None = None,
    save_sign_in: bool = True,
) -> str:
    """Return the rendered projections page HTML using a persistent browser profile.

    The profile keeps WordPress cookies between runs, so login is only needed when the
    saved session has expired. headless=None reads ETR_HEADLESS: "1" means headless.

    session shares the requests login: the browser starts with its cookies and, unless
    save_sign_in is false, writes a new sign-in back to it.
    """
    if headless is None:
        headless = os.environ.get("ETR_HEADLESS") == "1"
    logger.info("Starting browser (%s), profile %s.", "headless" if headless else "headed", PROFILE_DIR)
    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(PROFILE_DIR, headless=headless, service_workers="block")
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            guard = BrowserNetworkGuard(context.new_cdp_session(page), is_etr_url)
            keep_in = start_browser_session(context, session, save_sign_in)
            try:
                return _navigate_to_projections(
                    page, username, password, projections_url, guard, debug_html_path, keep_in=keep_in
                )
            except PlaywrightError:
                _check_network(guard)
                raise
        finally:
            with contextlib.suppress(Exception):
                context.close()
