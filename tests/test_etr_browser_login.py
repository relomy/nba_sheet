import contextlib
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest
from curl_cffi import requests as curl_requests

from nba_sheet.services.etr_outcome import Delivered, Failed, LockHeld
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.browser_login import (
    LOGIN_URL,
    BrowserLoginError,
    _load_projections,
    acquire_lock,
    log_in,
)
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.providers.etr_provider import ETR_PROJECTIONS_URL, EtrProvider
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML

WP_ADMIN_URL = "https://establishtherun.com/wp-admin/"


class _FakeLocator:
    def __init__(self, count: int) -> None:
        self._count = count

    def count(self) -> int:
        return self._count


class _FakePage:
    def __init__(self, has_login_form: bool = True, landing_url: str = WP_ADMIN_URL) -> None:
        self.url = LOGIN_URL
        self.filled: dict[str, str] = {}
        self._has_login_form = has_login_form
        self._landing_url = landing_url
        self.body = " PROJECTION_DATASET_1"
        self.handlers: dict[str, Any] = {}

    def on(self, event: str, callback: Any) -> None:
        self.handlers[event] = callback

    def goto(self, url: str, wait_until: str | None = None) -> None:
        self.url = url

    def set_default_timeout(self, timeout: int) -> None:
        assert timeout == browser_login.TIMEOUT_MS

    def title(self) -> str:
        return "Test page"

    def content(self) -> str:
        return f"<html>{self.url}{self.body}</html>"

    def screenshot(self, path: str) -> None:
        self.screenshot_path = path

    def locator(self, selector: str) -> _FakeLocator:
        return _FakeLocator(1 if self._has_login_form else 0)

    def fill(self, selector: str, value: str) -> None:
        self.filled[selector] = value

    def expect_navigation(self, wait_until: str | None = None) -> contextlib.AbstractContextManager[None]:
        return contextlib.nullcontext()

    def click(self, selector: str) -> None:
        self.url = self._landing_url


def test_log_in_fills_form_and_accepts_redirect_away_from_login() -> None:
    page = _FakePage()

    log_in(cast(Any, page), "user", "secret")

    assert page.filled == {"#user_login": "user", "#user_pass": "secret"}
    assert page.url == WP_ADMIN_URL


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [(429, "", "rate_limited"), (403, "Unusually high activity on this account", "account_blocked")],
)
def test_browser_login_stops_before_filling_form_on_terminal_response(status, body, expected) -> None:
    class TerminalPage(_FakePage):
        def goto(self, url, wait_until=None) -> Any:
            super().goto(url, wait_until)
            self.body = body
            return SimpleNamespace(status=status)

    page = TerminalPage()
    with pytest.raises(BrowserLoginError) as error:
        log_in(page, "user", "secret")
    assert page.filled == {}
    assert browser_login.browser_failure_category(error.value) == expected


def test_log_in_rejects_when_still_on_login_page() -> None:
    page = _FakePage(landing_url=LOGIN_URL)

    with pytest.raises(BrowserLoginError, match="still on the login page"):
        log_in(cast(Any, page), "user", "wrong")


def test_log_in_raises_when_login_form_missing() -> None:
    page = _FakePage(has_login_form=False)

    with pytest.raises(BrowserLoginError, match="Login form not found"):
        log_in(cast(Any, page), "user", "secret")


def test_acquire_lock_is_exclusive_until_closed(tmp_path) -> None:
    path = str(tmp_path / "etr.lock")

    first = acquire_lock(path)
    assert first is not None
    try:
        assert acquire_lock(path) is None
    finally:
        first.close()

    second = acquire_lock(path)
    assert second is not None
    second.close()


def _track_opened_handles(monkeypatch) -> list:
    opened: list = []
    real_open = open

    def tracking_open(*args, **kwargs):
        handle = real_open(*args, **kwargs)
        opened.append(handle)
        return handle

    monkeypatch.setattr("builtins.open", tracking_open)
    return opened


def test_acquire_lock_returns_open_handle_on_success(monkeypatch, tmp_path) -> None:
    handle = acquire_lock(str(tmp_path / "etr.lock"))

    assert handle is not None
    try:
        assert not handle.closed
    finally:
        handle.close()


def test_acquire_lock_closes_handle_and_returns_none_when_already_locked(monkeypatch, tmp_path) -> None:
    opened = _track_opened_handles(monkeypatch)
    monkeypatch.setattr(browser_login.fcntl, "flock", lambda *_a: (_ for _ in ()).throw(BlockingIOError()))

    assert acquire_lock(str(tmp_path / "etr.lock")) is None
    assert len(opened) == 1
    assert opened[0].closed


def test_acquire_lock_closes_handle_when_locking_fails_with_other_error(monkeypatch, tmp_path) -> None:
    opened = _track_opened_handles(monkeypatch)
    monkeypatch.setattr(browser_login.fcntl, "flock", lambda *_a: (_ for _ in ()).throw(OSError("boom")))

    with pytest.raises(OSError, match="boom"):
        acquire_lock(str(tmp_path / "etr.lock"))
    assert len(opened) == 1
    assert opened[0].closed


class _CookieFailedEtrService:
    is_logged_in = False
    username = "user"
    password = "secret"

    def get(self, url: str) -> None:  # pragma: no cover - must not be called when logged out
        raise AssertionError("cookie path should not be used when login failed")


def test_provider_uses_browser_html_when_cookie_login_failed(monkeypatch, tmp_path) -> None:
    current = datetime(2026, 2, 8, 17, 30, tzinfo=UTC)
    calls: list[tuple[str, str, str]] = []

    def fake_fetch(username: str, password: str, url: str, headless: bool = True) -> str:
        calls.append((username, password, url))
        return PROJECTION_HTML

    monkeypatch.setattr(etr_provider, "fetch_projections_html", fake_fetch)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, html: current if html == PROJECTION_HTML else None,
    )

    provider = EtrProvider(etr_service=cast(Any, _CookieFailedEtrService()), logger=logging.getLogger("test"))
    update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert calls == [("user", "secret", ETR_PROJECTIONS_URL)]
    assert update.changed is True
    assert update.updated_at == current
    assert isinstance(update.outcome, Delivered) and update.outcome.via == "browser"


def test_provider_returns_no_response_when_browser_fails(monkeypatch, tmp_path) -> None:
    def failing_fetch(username: str, password: str, url: str, headless: bool = True) -> str:
        raise BrowserLoginError("Login failed: still on the login page.")

    monkeypatch.setattr(etr_provider, "fetch_projections_html", failing_fetch)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))

    provider = EtrProvider(etr_service=cast(Any, _CookieFailedEtrService()), logger=logging.getLogger("test"))
    update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert update.changed is False
    assert update.outcome == Failed("sign_in_required")


def test_provider_skips_browser_when_another_run_holds_lock(monkeypatch, tmp_path) -> None:
    path = str(tmp_path / "etr.lock")
    held = acquire_lock(path)
    assert held is not None

    def unexpected_fetch(username: str, password: str, url: str, headless: bool = True) -> str:
        raise AssertionError("browser should not start while another run holds the lock")

    monkeypatch.setattr(etr_provider, "fetch_projections_html", unexpected_fetch)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", path)

    provider = EtrProvider(etr_service=cast(Any, _CookieFailedEtrService()), logger=logging.getLogger("test"))
    try:
        update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)
    finally:
        held.close()

    assert update.outcome == LockHeld()


PROJECTIONS = "https://establishtherun.com/draftkings-nba-projections/"


def test_load_projections_reuses_saved_session_without_login(monkeypatch) -> None:
    page = _FakePage(has_login_form=False)
    page.body = " You are logged in to the account. PROJECTION_DATASET_1"
    monkeypatch.setattr(
        "nba_sheet.services.implementations.etr.browser_login.log_in",
        lambda *_args: (_ for _ in ()).throw(AssertionError("login should be skipped")),
    )

    html = _load_projections(cast(Any, page), "user", "secret", PROJECTIONS)

    assert "PROJECTION_DATASET_1" in html


@pytest.mark.parametrize("category", ["rate_limited", "account_blocked"])
def test_browser_stops_on_terminal_etr_subrequest(category) -> None:
    class RateLimitedPage(_FakePage):
        def goto(self, url, wait_until=None) -> Any:
            assert url == browser_login.ACCOUNT_URL
            super().goto(url, wait_until)
            self.body = "You are logged in to the account."
            url = "https://establishtherun.com/wp-json/etr"
            if category == "rate_limited":
                self.handlers["response"](SimpleNamespace(status=429, url=url))
            else:
                response = SimpleNamespace(
                    status=403,
                    headers={"content-type": "text/html; charset=utf-8"},
                    text=lambda: "Unusually high activity on this account",
                )
                self.handlers["requestfinished"](SimpleNamespace(url=url, response=lambda: response))
            return SimpleNamespace(status=200)

    with pytest.raises(BrowserLoginError) as error:
        _load_projections(RateLimitedPage(), "user", "secret", PROJECTIONS)
    assert browser_login.browser_failure_category(error.value) == category


def test_load_projections_logs_in_when_session_expired(monkeypatch) -> None:
    page = _FakePage(has_login_form=True)
    calls: list[str] = []

    def fake_log_in(page_arg: Any, username: str, password: str, **_kwargs: Any) -> None:
        calls.append(username)
        page_arg.url = WP_ADMIN_URL

    monkeypatch.setattr("nba_sheet.services.implementations.etr.browser_login.log_in", fake_log_in)

    _load_projections(cast(Any, page), "user", "secret", PROJECTIONS)

    assert calls == ["user"]
    assert page.url == PROJECTIONS


@pytest.mark.parametrize(
    "status, body",
    [(403, ""), (200, "<html>Log In</html>"), (200, PROJECTION_HTML.replace("5400", "0")), (None, "")],
    ids=["forbidden", "login-page", "unusable-projection", "request-error"],
)
def test_signed_in_requests_failure_uses_browser_projections(monkeypatch, tmp_path, status, body) -> None:
    def get(url):
        assert url == ETR_PROJECTIONS_URL
        if status is None:
            raise curl_requests.RequestsError("offline")
        return SimpleNamespace(status_code=status, text=body)

    service = SimpleNamespace(is_logged_in=True, username="user", password="secret", get=get)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(etr_provider, "fetch_projections_html", lambda *_args: PROJECTION_HTML)

    update = EtrProvider(cast(Any, service)).check_update(previous_updated_at=None, now=FIXED_NOW)

    assert update.changed is True
    assert isinstance(update.outcome, Delivered) and update.outcome.via == "browser"
    assert list(update.outcome.projections.records) == ["Player A"]


def test_provider_treats_lock_io_error_as_unavailable(monkeypatch, tmp_path) -> None:
    previous = datetime(2026, 2, 8, 17, 30, tzinfo=UTC)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "missing" / "etr.lock"))
    provider = EtrProvider(cast(Any, _CookieFailedEtrService()))

    update = provider.check_update(previous_updated_at=previous, now=FIXED_NOW)

    assert (update.changed, update.updated_at) == (False, previous)
    assert isinstance(update.outcome, Failed)


@pytest.mark.parametrize("dump_html", [False, True])
def test_missing_rendered_data_preserves_signed_in_profile(monkeypatch, tmp_path, dump_html) -> None:
    monkeypatch.chdir(tmp_path)
    profile = tmp_path / "profile"
    profile.mkdir()
    state = profile / "saved-session"
    state.write_text("session")
    output = tmp_path / "diagnostic.html"
    page = _FakePage(has_login_form=False)
    page.body = " You are logged in to the account."
    closed = []
    context = SimpleNamespace(pages=[page], close=lambda: closed.append(True))
    chromium = SimpleNamespace(launch_persistent_context=lambda *_args, **_kwargs: context)
    monkeypatch.setattr(browser_login, "PROFILE_DIR", str(profile))
    monkeypatch.setattr(
        browser_login, "sync_playwright", lambda: contextlib.nullcontext(SimpleNamespace(chromium=chromium))
    )

    html = browser_login.fetch_projections_html(
        "user", "secret", PROJECTIONS, debug_html_path=output if dump_html else None
    )

    assert html == page.content()
    assert EtrProvider(cast(Any, _CookieFailedEtrService())).fetch(html).records == {}
    assert closed == [True]
    assert state.read_text() == "session"
    assert sorted(p.name for p in tmp_path.iterdir()) == (["diagnostic.html", "profile"] if dump_html else ["profile"])
    if dump_html:
        assert output.read_text() == page.content()
