"""Check ETR authentication and parsing without updating sheets.

By default the check uses the updater's saved session and never signs in. Only --sign-in submits credentials,
and only it writes the saved session.
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
from collections.abc import Callable
from datetime import UTC
from functools import partial, wraps
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from dotenv import load_dotenv

from nba_sheet import clock
from nba_sheet.clock import Now
from nba_sheet.config import etr_cooldown_path, load_config
from nba_sheet.services.etr_cooldown import (
    AFTER_LAST_TIP,
    INTERVAL_NOT_ELAPSED,
    NBA_SCHEDULE,
    CooldownDecision,
    EtrCooldown,
)
from nba_sheet.services.implementations.etr.browser_login import (
    LOCK_PATH,
    acquire_lock,
    browser_failure_category,
    fetch_projections_html,
)
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, classify_etr_page, terminal_category
from nba_sheet.services.implementations.etr.parser import EtrParser
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.providers.etr_provider import ETR_PROJECTIONS_URL, EtrProvider, usable_projection
from nba_sheet.services.slate_window import production_slate_window

logger = logging.getLogger(__name__)

_MESSAGE_LIMIT = 200
_BLOCKS = {EtrPageCategory.ACCOUNT_BLOCKED, EtrPageCategory.LOCKED_OUT, EtrPageCategory.RATE_LIMITED}


def _report_cooldown(result: dict[str, object], now: Now) -> None:
    """Read the persisted ETR state and report what holds the updater back. Never writes it.

    A failure cooldown is a `cooldown` warning; the minimum fetch interval and the end of the slate are
    ordinary schedule states, reported as `fetch_interval` and `after_last_tip` without a warning.
    """
    cooldown = EtrCooldown(etr_cooldown_path(), now, production_slate_window, nba_scheduling=True)
    decision = cooldown.peek()
    if not decision.allowed:
        _report_skip(result, decision)


def _finish(result: dict[str, object], now: Now) -> None:
    """Print the result; a block or 429 this check saw also holds the updater back."""
    category = result.get("category")
    if isinstance(category, str) and category in _BLOCKS:
        cooldown = EtrCooldown(etr_cooldown_path(), now, production_slate_window, nba_scheduling=True)
        if not cooldown.record_outside_failure(category):
            logger.warning("The ETR block could not be recorded; the updater may contact ETR too soon.")
    print(json.dumps(result, sort_keys=True))


def _unless_held[**P](check: Callable[P, int]) -> Callable[P, int]:
    """Run the check only while no block hold is active; otherwise report the hold without contacting ETR."""

    @wraps(check)
    def run(*args: P.args, **kwargs: P.kwargs) -> int:
        hold = EtrCooldown(etr_cooldown_path(), partial(clock.now, UTC)).block_hold()
        if hold is None:
            return check(*args, **kwargs)
        result: dict[str, object] = {"url": ETR_PROJECTIONS_URL, "usable_rows": 0}
        _report_skip(result, hold)
        logger.warning("ETR was not contacted: a block hold is active.")
        print(json.dumps(result, sort_keys=True))
        return 1

    return run


def _report_skip(result: dict[str, object], decision: CooldownDecision) -> None:
    until = decision.until.isoformat() if decision.until else None
    if decision.category == NBA_SCHEDULE:
        release = decision.nba_release.isoformat() if decision.nba_release else None
        _report_nba_schedule(result, until, release)
    elif decision.category == AFTER_LAST_TIP:
        result["after_last_tip"] = True
        logger.info("ETR is skipped until tomorrow: every game today has tipped off.")
    elif decision.category == INTERVAL_NOT_ELAPSED:
        result["fetch_interval"] = {"elapsed": False, "until": until}
        logger.info("ETR minimum fetch interval has not elapsed; next fetch allowed at %s.", until)
    else:
        result["cooldown"] = {"active": True, "category": decision.category, "until": until}
        logger.warning("ETR cooldown is active: category=%s, resumes at %s.", decision.category, until)


def _report_nba_schedule(result: dict[str, object], until: str | None, release: str | None) -> None:
    schedule: dict[str, object] = {"skipped": True, "until": until}
    result["nba_schedule"] = schedule
    if until is None:
        logger.info("ETR NBA schedule skip: no NBA games today.")
    elif release is not None:
        schedule["release"] = release
        logger.info("ETR NBA schedule skip: projections are due at %s; next fetch allowed at %s.", release, until)
    else:
        logger.info("ETR NBA schedule skip: projections are due at %s.", until)


def _usable_rows(service: EtrService, text: str) -> int:
    projections = EtrProvider(service).fetch(text, include_all=False)
    return sum(usable_projection(record) for record in projections.records.values())


def _record_page_category(
    result: dict[str, object], text: str, cf_mitigated: str | None = None, *, status: int = 200
) -> None:
    """Add the classifier category when the fetched page has no usable rows."""
    category = terminal_category(status, text) or classify_etr_page(
        text, cf_mitigated, has_usable_rows=bool(result["usable_rows"])
    )
    if category is not EtrPageCategory.USABLE:
        result["category"] = category.value


def _record_exception(result: dict[str, object], exc: Exception, service: EtrService) -> None:
    message = str(exc)
    for secret in (service.username, service.password):
        if secret:
            message = message.replace(secret, "***")
    result["category"] = browser_failure_category(exc)
    result["exception_class"] = type(exc).__name__
    result["exception_message"] = message[:_MESSAGE_LIMIT]


def _record_chromium_response(response: requests.Response, result: dict[str, object], now: Now) -> None:
    cf_mitigated = response.headers.get("cf-mitigated")
    category = classify_etr_page(response.text, cf_mitigated)
    result["status"] = response.status_code
    if response.status_code == 200 and category is not EtrPageCategory.ACCOUNT_BLOCKED and cf_mitigated != "challenge":
        result["usable_rows"] = _usable_rows(EtrService("", "", now=now), response.text)
        category = classify_etr_page(response.text, cf_mitigated, has_usable_rows=bool(result["usable_rows"]))
    result["cloudflare_challenge"] = category is EtrPageCategory.CLOUDFLARE_CHALLENGE
    _record_page_category(result, response.text, cf_mitigated, status=response.status_code)


def _chromium_login_cookies(profile: str | None):
    YoutubeDL = import_module("yt_dlp").YoutubeDL
    with YoutubeDL({"quiet": True, "no_warnings": True, "cookiesfrombrowser": ("chromium", profile)}) as browser:
        return [
            cookie
            for cookie in browser.cookiejar
            if cookie.domain.lstrip(".").lower() == "establishtherun.com"
            and cookie.name.startswith("wordpress_logged_in_")
        ]


@_unless_held
def _check_chromium(profile: str | None) -> int:
    """Probe the existing ETR login without touching the updater cache."""
    result: dict[str, object] = {"url": ETR_PROJECTIONS_URL, "usable_rows": 0}
    now = partial(clock.now, UTC)  # a clock, not a value: the cooldown and cookie jar read it as time passes
    _report_cooldown(result, now)
    try:
        cookies = _chromium_login_cookies(profile)
        if not cookies:
            result["error"] = "no_etr_session_cookies"
        else:
            with requests.Session() as session:
                for cookie in cookies:
                    session.cookies.set_cookie(cookie)
                response = session.get(ETR_PROJECTIONS_URL, timeout=20, allow_redirects=False)
            _record_chromium_response(response, result, now)
    except ImportError:
        result["error"] = "yt_dlp_not_installed"
    except requests.RequestException:
        result["error"] = "projection_request_failed"
    except Exception:
        # Diagnostic CLI: any failure becomes a JSON error code; the traceback goes to the log.
        logger.exception("Chromium session check failed")
        result["error"] = "chromium_session_check_failed"
    _finish(result, now)
    return 0 if result["usable_rows"] else 1


@_unless_held
def _check_rendered_html(path: Path) -> int:
    now = partial(clock.now, UTC)  # a clock, not a value: the cooldown and cookie jar read it as time passes
    service = _configured_service(now)
    result: dict[str, object] = {"url": ETR_PROJECTIONS_URL, "usable_rows": 0}
    _report_cooldown(result, now)
    try:
        lock = acquire_lock(LOCK_PATH)
        if lock is None:
            result["error"] = "browser_profile_locked"
        else:
            with lock:
                html = fetch_projections_html(
                    service.username,
                    service.password,
                    ETR_PROJECTIONS_URL,
                    debug_html_path=path,
                    session=service,
                    save_sign_in=False,  # a diagnostic reads the updater's session and never writes it
                )
            result["usable_rows"] = _usable_rows(service, html)
            _record_page_category(result, html)
    except Exception as exc:
        # Diagnostic CLI: any failure becomes JSON fields; the traceback goes to the log.
        logger.exception("Rendered projection check failed")
        _record_exception(result, exc, service)
    _finish(result, now)
    return 0 if result["usable_rows"] else 1


def _record_login_stop(result: dict[str, object], service: EtrService) -> None:
    category = EtrPageCategory.SIGN_IN_CAPPED if service.sign_in_capped else service.terminal_failure
    if category is not None:
        result["category"] = category.value


def _configured_service(now: Now) -> EtrService:
    load_dotenv()
    config = load_config()
    return EtrService(config["etr_username"], config["etr_password"], now=now)


def _resume_saved_session(result: dict[str, object], service: EtrService, copy: Path) -> None:
    """Try the updater's saved session on a copy, so this check cannot change or delete the updater's file."""
    try:
        shutil.copyfile(service.COOKIE_FILE, copy)
    except FileNotFoundError:
        pass
    except OSError as exc:
        logger.warning("Could not read the saved ETR session: %s", type(exc).__name__)
    service.COOKIE_FILE = str(copy)
    if service.load_cookies() or service.terminal_failure is not None:
        return
    if service.challenged:  # Cloudflare answered, so ETR has not judged the session
        result["category"] = EtrPageCategory.CLOUDFLARE_CHALLENGE.value
    else:
        result["error"] = "saved_session_rejected" if service.saved_session_tried else "no_usable_saved_session"


def _sign_in(result: dict[str, object], service: EtrService, scratch: Path) -> None:
    """Sign in afresh; only a successful login replaces the updater's saved session."""
    saved = service.COOKIE_FILE
    service.COOKIE_FILE = str(scratch)  # nothing there, so login() submits the credentials
    service.login()
    if service.is_logged_in:
        service.COOKIE_FILE = saved
        result["session_saved"] = service.save_cookies()


def _exit_code(result: dict[str, object]) -> int:
    """0 needs usable rows and, after a sign-in, a saved session."""
    usable = result.get("status") == 200 and result.get("usable_rows", 0)
    return 0 if usable and result.get("session_saved", True) else 1


@_unless_held
def main(*, sign_in: bool = False) -> int:
    now = partial(clock.now, UTC)  # a clock, not a value: the cooldown and cookie jar read it as time passes
    service = _configured_service(now)
    url = ETR_PROJECTIONS_URL
    result: dict[str, object] = {"url": url, "authenticated": False}
    _report_cooldown(result, now)
    with TemporaryDirectory(prefix="nba-sheet-etr-check-") as directory:
        establish = _sign_in if sign_in else _resume_saved_session
        establish(result, service, Path(directory) / "cookies.pkl")
        result["authenticated"] = service.is_logged_in
        _record_login_stop(result, service)
        if service.is_logged_in:
            response = service.get(url)
            result["status"] = response.status_code
            result["content_type"] = response.headers.get("Content-Type", "").split(";", 1)[0]
            parser = EtrParser()
            projections = EtrProvider(service).fetch(response.text, include_all=False)
            result["projection_rows"] = len(projections.records)
            result["usable_rows"] = sum(usable_projection(record) for record in projections.records.values())
            _record_page_category(
                result, response.text, response.headers.get("cf-mitigated"), status=response.status_code
            )
            updated = parser.parse_projections_last_updated(response.text)
            result["updated_at"] = updated.isoformat() if updated else None
    _finish(result, now)
    return _exit_code(result)


def _argument_parser() -> argparse.ArgumentParser:
    arguments = argparse.ArgumentParser(description=__doc__)
    mode = arguments.add_mutually_exclusive_group()
    mode.add_argument("--chromium", action="store_true", help="Check an existing Chromium ETR session")
    mode.add_argument("--rendered-html", type=Path, metavar="PATH", help="Save the Playwright-rendered page to PATH")
    mode.add_argument(
        "--sign-in",
        action="store_true",
        help="Submit the credentials (counts toward the daily limit) and, on success, replace the updater's saved "
        "session. This may end other ETR sessions on the account.",
    )
    arguments.add_argument("--profile", help="Chromium profile name or path")
    return arguments


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    options = _argument_parser().parse_args()
    if options.chromium:
        raise SystemExit(_check_chromium(options.profile))
    if options.rendered_html is not None:
        raise SystemExit(_check_rendered_html(options.rendered_html))
    raise SystemExit(main(sign_in=options.sign_in))
