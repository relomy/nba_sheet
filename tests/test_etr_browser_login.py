import contextlib
import logging
from datetime import datetime, timezone
from typing import Any, cast

import pytest

from nba_sheet.services.implementations.etr.browser_login import (
    LOGIN_URL,
    BrowserLoginError,
    SavedSessionError,
    _load_projections,
    acquire_lock,
    log_in,
)
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.providers.etr_provider import ETR_PROJECTIONS_URL, EtrProvider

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

    def goto(self, url: str, wait_until: str | None = None) -> None:
        self.url = url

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


class _CookieFailedEtrService:
    is_logged_in = False
    username = "user"
    password = "secret"

    def get(self, url: str) -> None:  # pragma: no cover - must not be called when logged out
        raise AssertionError("cookie path should not be used when login failed")


def test_provider_uses_browser_html_when_cookie_login_failed(monkeypatch, tmp_path) -> None:
    current = datetime(2026, 2, 8, 17, 30, tzinfo=timezone.utc)
    calls: list[tuple[str, str, str]] = []

    def fake_fetch(username: str, password: str, url: str, headless: bool = True) -> str:
        calls.append((username, password, url))
        return "<html>projections</html>"

    monkeypatch.setattr(etr_provider, "fetch_projections_html", fake_fetch)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, html: current if html == "<html>projections</html>" else None,
    )

    provider = EtrProvider(etr_service=cast(Any, _CookieFailedEtrService()), logger=logging.getLogger("test"))
    update = provider.check_update(previous_updated_at=None)

    assert calls == [("user", "secret", ETR_PROJECTIONS_URL)]
    assert update.changed is True
    assert update.updated_at == current
    assert update.metadata["response"].text == "<html>projections</html>"


def test_provider_returns_no_response_when_browser_fails(monkeypatch, tmp_path) -> None:
    def failing_fetch(username: str, password: str, url: str, headless: bool = True) -> str:
        raise BrowserLoginError("Login failed: still on the login page.")

    monkeypatch.setattr(etr_provider, "fetch_projections_html", failing_fetch)
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))

    provider = EtrProvider(etr_service=cast(Any, _CookieFailedEtrService()), logger=logging.getLogger("test"))
    update = provider.check_update(previous_updated_at=None)

    assert update.changed is False
    assert update.metadata["response"] is None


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
        update = provider.check_update(previous_updated_at=None)
    finally:
        held.close()

    assert update.metadata["response"] is None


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


def test_load_projections_flags_saved_session_without_data(monkeypatch) -> None:
    page = _FakePage(has_login_form=False)
    page.body = " You are logged in to the account."
    monkeypatch.setattr(
        "nba_sheet.services.implementations.etr.browser_login.log_in",
        lambda *_args: (_ for _ in ()).throw(AssertionError("login should be skipped")),
    )

    with pytest.raises(SavedSessionError):
        _load_projections(cast(Any, page), "user", "secret", PROJECTIONS)


def test_load_projections_logs_in_when_session_expired(monkeypatch) -> None:
    page = _FakePage(has_login_form=True)
    calls: list[str] = []

    def fake_log_in(page_arg: Any, username: str, password: str) -> None:
        calls.append(username)
        page_arg.url = WP_ADMIN_URL

    monkeypatch.setattr("nba_sheet.services.implementations.etr.browser_login.log_in", fake_log_in)

    _load_projections(cast(Any, page), "user", "secret", PROJECTIONS)

    assert calls == ["user"]
    assert page.url == PROJECTIONS
