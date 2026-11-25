"""Backup ETR projections downloader: logs in with Playwright and clicks "Download CSV".

Standalone fallback for the requests-based ETR login in
src/nba_sheet/services/implementations/etr_service.py.

Setup (one time):
    .venv/bin/python -m pip install playwright
    .venv/bin/python -m playwright install chromium

Usage:
    ETR_USERNAME=... ETR_PASSWORD=... .venv/bin/python scripts/etr_csv_backup.py
    ETR_HEADLESS=0 ... to watch the browser; OUTPUT_DIR=... to change the destination.

Credentials come only from the environment and are never printed.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError  # ty: ignore[unresolved-import]
from playwright.sync_api import sync_playwright  # ty: ignore[unresolved-import]

LOGIN_URL = "https://establishtherun.com/wp-login.php"
PROJECTIONS_URL = "https://establishtherun.com/draftkings-nba-projections/?site=DK"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "etr_csv_backup"
TIMEOUT_MS = 30_000


def log_in(page, username: str, password: str) -> None:
    page.goto(LOGIN_URL, wait_until="domcontentloaded")
    if page.locator("#user_login").count() == 0:
        screenshot = DEFAULT_OUTPUT_DIR / "login_page_debug.png"
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshot))
        raise RuntimeError(
            f"Login form not found. Page title: {page.title()!r}, URL: {page.url}. "
            f"Screenshot saved to {screenshot}. The site may be blocking automated browsers; "
            "try ETR_HEADLESS=0."
        )
    page.fill("#user_login", username)
    page.fill("#user_pass", password)
    # Wait for the submit-triggered navigation itself; checking the URL right after
    # click() can read the login page before the redirect has started.
    with page.expect_navigation(wait_until="domcontentloaded"):
        page.click("#wp-submit")
    if "wp-login.php" in page.url:
        # WordPress shows its own reason (e.g. wrong password) in #login_error. It may
        # echo the username back, but it never echoes the password.
        error_box = page.locator("#login_error")
        detail = error_box.inner_text().strip() if error_box.count() else "no #login_error message on page"
        raise RuntimeError(
            f"Login failed: still on the login page ({page.url}; title {page.title()!r}). "
            f"WordPress says: {detail!r}. Check ETR_USERNAME and ETR_PASSWORD."
        )


def download_csv(page, output_dir: Path) -> Path:
    page.goto(PROJECTIONS_URL, wait_until="domcontentloaded")
    button = page.get_by_role("button", name="Download CSV")
    button.wait_for(state="visible", timeout=TIMEOUT_MS)
    with page.expect_download(timeout=TIMEOUT_MS) as download_info:
        button.click()
    download = download_info.value
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = output_dir / f"etr_projections_DK_{stamp}.csv"
    download.save_as(str(target))
    return target


def main() -> int:
    username = os.environ.get("ETR_USERNAME", "")
    password = os.environ.get("ETR_PASSWORD", "")
    if not username or not password:
        print("Set ETR_USERNAME and ETR_PASSWORD in the environment.", file=sys.stderr)
        return 2

    headless = os.environ.get("ETR_HEADLESS", "1") != "0"
    output_dir = Path(os.environ.get("OUTPUT_DIR", DEFAULT_OUTPUT_DIR))

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=headless)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.set_default_timeout(TIMEOUT_MS)
            try:
                log_in(page, username, password)
                target = download_csv(page, output_dir)
                print(f"Saved {target}")
            finally:
                context.close()
                browser.close()
    except PlaywrightTimeoutError as exc:
        print(f"Timed out waiting for the page or download: {exc}", file=sys.stderr)
        return 1
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
