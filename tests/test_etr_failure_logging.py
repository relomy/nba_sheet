import logging
from types import SimpleNamespace
from typing import Any, cast

import pytest
from curl_cffi import requests as curl_requests

from nba_sheet.services.etr_outcome import Delivered, Failed, LockHeld
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.browser_login import (
    ACCOUNT_URL,
    BrowserLoginError,
    EtrAccountBlockedError,
    acquire_lock,
    fetch_projections_html,
    log_in,
)
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.providers.etr_provider import ETR_PROJECTIONS_URL, EtrProvider
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML
from tests.test_etr_browser_login import WP_ADMIN_URL, _CookieFailedEtrService, _FakePage, install_fake_browser

pytestmark = pytest.mark.usefixtures("frozen_now")

BLOCK = "<p>We’ve noticed unusually high activity on this account. Please try again later.</p>"
SECRET_BODY = "SECRET_PAGE_BODY_MARKER"


class _BlockedPage(_FakePage):
    """Shows the block page on the chosen URL (account, login result or projections)."""

    def __init__(self, blocked_url: str, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.blocked_url = blocked_url

    def content(self) -> str:
        return BLOCK if self.url == self.blocked_url else super().content()


def test_block_page_at_account_check_ends_fetch_without_login(monkeypatch) -> None:
    page = _BlockedPage(ACCOUNT_URL)
    monkeypatch.setattr(
        browser_login, "log_in", lambda *_a: (_ for _ in ()).throw(AssertionError("login must not be attempted"))
    )

    install_fake_browser(monkeypatch, page)
    with pytest.raises(EtrAccountBlockedError):
        fetch_projections_html("user", "secret", ETR_PROJECTIONS_URL)

    assert page.filled == {}


def test_block_page_after_login_raises() -> None:
    page = _BlockedPage(WP_ADMIN_URL)

    with pytest.raises(EtrAccountBlockedError):
        log_in(cast(Any, page), "user", "secret")


def test_block_page_on_projections_page_raises_after_saving_debug_html(monkeypatch, tmp_path) -> None:
    page = _FakePage()
    page.body = " You are logged in to the account."
    page.content = lambda: BLOCK if page.url == ETR_PROJECTIONS_URL else "You are logged in to"  # type: ignore[method-assign]
    debug = tmp_path / "debug.html"

    install_fake_browser(monkeypatch, page)
    with pytest.raises(EtrAccountBlockedError):
        fetch_projections_html("user", "secret", ETR_PROJECTIONS_URL, debug_html_path=debug)

    assert "unusually high activity" in debug.read_text()


def _provider(monkeypatch, tmp_path, fetch) -> EtrProvider:
    monkeypatch.setattr(etr_provider, "fetch_projections_html", fetch)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    return EtrProvider(cast(Any, _CookieFailedEtrService()), logger=logging.getLogger("etr-test"))


def _raise(exc: Exception):
    def fetch(*_args: Any, **_kwargs: Any) -> str:
        raise exc

    return fetch


@pytest.mark.parametrize(
    ("fetch", "expected"),
    [
        (_raise(EtrAccountBlockedError("blocked")), "category=account_blocked"),
        (_raise(BrowserLoginError("Login failed: still on the login page.")), "category=sign_in_required"),
        (_raise(BrowserLoginError("Login form not found")), "category=sign_in_required"),
        (_raise(TimeoutError("took too long")), "category=error exception=TimeoutError"),
        (lambda *_a, **_k: "<title>Just a moment...</title>", "category=cloudflare_challenge"),
        (lambda *_a, **_k: "<html>no rows</html>", "category=unusable_projections"),
        (lambda *_a, **_k: BLOCK, "category=account_blocked"),
        (lambda *_a, **_k: '<form action="/wp-login.php"></form>', "category=sign_in_required"),
    ],
)
def test_each_failure_logs_one_categorised_warning(monkeypatch, tmp_path, caplog, fetch, expected) -> None:
    provider = _provider(monkeypatch, tmp_path, fetch)

    with caplog.at_level(logging.INFO, logger="etr-test"):
        update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert update.changed is False and not isinstance(update.outcome, Delivered)
    failures = [r for r in caplog.records if r.name == "etr-test" and r.levelno >= logging.WARNING]
    assert len(failures) == 1
    message = failures[0].getMessage()
    assert message.startswith("ETR fetch failed: category=")
    assert expected in message
    assert "Failed to retrieve usable ETR projections." not in caplog.text


def test_requests_cloudflare_header_is_classified(monkeypatch, tmp_path, caplog) -> None:
    response = SimpleNamespace(status_code=200, text="<html></html>", headers={"cf-mitigated": "challenge"})
    service = SimpleNamespace(is_logged_in=True, username="u", password="p", get=lambda _url: response)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    held = acquire_lock(str(tmp_path / "etr.lock"))
    assert held is not None
    provider = EtrProvider(cast(Any, service), logger=logging.getLogger("etr-test"))

    with caplog.at_level(logging.INFO, logger="etr-test"):
        try:
            provider.check_update(previous_updated_at=None, now=FIXED_NOW)
        finally:
            held.close()

    assert "ETR fetch failed: category=cloudflare_challenge" in caplog.text


def test_curl_cffi_response_cloudflare_header_is_classified(monkeypatch, tmp_path, caplog) -> None:
    response = curl_requests.Response()
    response.status_code = 200
    response.content = b"<html></html>"
    response.headers["cf-mitigated"] = "challenge"
    service = SimpleNamespace(is_logged_in=True, username="u", password="p", get=lambda _url: response)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    held = acquire_lock(str(tmp_path / "etr.lock"))
    assert held is not None
    provider = EtrProvider(cast(Any, service), logger=logging.getLogger("etr-test"))

    with caplog.at_level(logging.INFO, logger="etr-test"):
        try:
            provider.check_update(previous_updated_at=None, now=FIXED_NOW)
        finally:
            held.close()

    assert "ETR fetch failed: category=cloudflare_challenge" in caplog.text


def test_lock_held_is_logged_but_not_a_failure(monkeypatch, tmp_path, caplog) -> None:
    path = str(tmp_path / "etr.lock")
    held = acquire_lock(path)
    assert held is not None
    provider = _provider(monkeypatch, tmp_path, _raise(AssertionError("must not start")))

    with caplog.at_level(logging.INFO, logger="etr-test"):
        try:
            provider.check_update(previous_updated_at=None, now=FIXED_NOW)
        finally:
            held.close()

    assert "Another ETR browser login is running" in caplog.text
    assert "ETR fetch failed" not in caplog.text
    assert not [r for r in caplog.records if r.name == "etr-test" and r.levelno >= logging.WARNING]


def test_lock_held_skip_hides_the_requests_failure(monkeypatch, tmp_path) -> None:
    response = SimpleNamespace(status_code=200, text="<html>wp-login</html>", headers={})
    service = SimpleNamespace(is_logged_in=True, username="u", password="p", get=lambda _url: response)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    held = acquire_lock(str(tmp_path / "etr.lock"))
    assert held is not None
    provider = EtrProvider(cast(Any, service), logger=logging.getLogger("etr-test"))
    try:
        update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)
    finally:
        held.close()
    assert update.outcome == LockHeld()


def test_logs_exclude_page_bodies_and_credentials(monkeypatch, tmp_path, caplog) -> None:
    html = f"<html>{SECRET_BODY}</html>"
    provider = _provider(monkeypatch, tmp_path, lambda *_a, **_k: html)

    with caplog.at_level(logging.DEBUG, logger="etr-test"):
        provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert SECRET_BODY not in caplog.text
    assert "secret" not in caplog.text


def test_success_still_returns_projections_without_failure_log(monkeypatch, tmp_path, caplog) -> None:
    provider = _provider(monkeypatch, tmp_path, lambda *_a, **_k: PROJECTION_HTML)

    with caplog.at_level(logging.INFO, logger="etr-test"):
        update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert update.changed is True
    assert "ETR fetch failed" not in caplog.text


def test_block_page_from_requests_ends_the_fetch_before_the_browser(monkeypatch, tmp_path, caplog) -> None:
    calls: list[str] = []

    def browser(*_args: Any, **_kwargs: Any) -> str:
        calls.append("browser")
        raise TimeoutError("took too long")

    response = SimpleNamespace(status_code=200, text=BLOCK, headers={})
    service = SimpleNamespace(is_logged_in=True, username="u", password="p", get=lambda _url: response)
    monkeypatch.setattr(etr_provider, "fetch_projections_html", browser)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    provider = EtrProvider(cast(Any, service), logger=logging.getLogger("etr-test"))

    with caplog.at_level(logging.INFO, logger="etr-test"):
        update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert calls == []
    assert update.outcome == Failed("account_blocked")
    assert "ETR fetch failed: category=account_blocked" in caplog.text


def test_http_429_keeps_cached_projections_even_if_browser_could_deliver(tmp_path) -> None:
    calls: list[str] = []

    def browser(*_args: Any, **_kwargs: Any) -> str:
        calls.append("browser")
        return PROJECTION_HTML

    response = SimpleNamespace(status_code=429, text="", headers={})
    service = SimpleNamespace(is_logged_in=True, username="u", password="p", get=lambda _url: response)
    provider = EtrProvider(cast(Any, service), fetch_html=browser, lock_path=str(tmp_path / "etr.lock"))

    update = provider.check_update(previous_updated_at=FIXED_NOW, now=FIXED_NOW)

    assert calls == []
    assert update.updated_at == FIXED_NOW
    assert update.outcome == Failed("rate_limited")
