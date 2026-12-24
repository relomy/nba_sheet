"""One ETR login for requests and the browser, and what the log says when ETR rejects it."""

import logging
import pickle
from datetime import timedelta
from types import SimpleNamespace
from typing import Any, cast

import pytest
from curl_cffi import requests as curl_requests
from playwright.sync_api import Error as PlaywrightError

from nba_sheet.services.etr_outcome import Delivered
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.providers.etr_provider import EtrProvider
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML, FakeClock
from tests.test_etr_browser_login import PROJECTIONS, _FakePage, install_fake_browser

pytestmark = pytest.mark.usefixtures("frozen_now")

LOGGED_IN = "wordpress_logged_in_abc"
EXPIRES = int(FIXED_NOW.timestamp()) + 14 * 24 * 60 * 60


def _browser_cookie(name: str, domain: str = "establishtherun.com", **over: Any) -> dict[str, Any]:
    cookie = {"name": name, "value": f"v-{name}", "domain": domain, "path": "/", "expires": EXPIRES}
    return cookie | {"httpOnly": True, "secure": True} | over


class _Context:
    def __init__(self, held: list[dict[str, Any]] | None = None) -> None:
        self.added: list[dict[str, Any]] = []
        self.held = held or []

    def add_cookies(self, cookies: list[dict[str, Any]]) -> None:
        self.added += cookies

    def cookies(self) -> list[dict[str, Any]]:
        return self.held


class _Page(_FakePage):
    """A login page; the account page says logged in only once the browser holds the saved login."""

    def __init__(self, context: _Context, body: str = PROJECTION_HTML, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.context = context
        self.checked: list[str] = []
        self.body = body

    def content(self) -> str:
        logged_in = any(cookie["name"] == LOGGED_IN for cookie in self.context.added)
        return ("You are logged in to ETR " if logged_in else "") + self.body

    def check(self, selector: str) -> None:
        self.checked.append(selector)


def _install(monkeypatch, page: _Page) -> None:
    context = page.context
    install_fake_browser(monkeypatch, page, add_cookies=context.add_cookies, cookies=context.cookies)


def _service(tmp_path, now=lambda: FIXED_NOW) -> EtrService:
    service = EtrService("secret-user", "secret-pw", now=now)
    service.COOKIE_FILE = str(tmp_path / "cookies.pkl")
    return service


def _save_session(service: EtrService, *cookies: dict[str, Any]) -> None:
    service.save_browser_cookies(list(cookies))


def test_browser_takes_the_saved_login_and_does_not_sign_in(monkeypatch, tmp_path) -> None:
    _save_session(_service(tmp_path), _browser_cookie(LOGGED_IN, ".establishtherun.com"))
    context = _Context()
    page = _Page(context)
    _install(monkeypatch, page)
    monkeypatch.setattr(browser_login, "log_in", lambda *_a, **_k: pytest.fail("signed in"))

    browser_login.fetch_projections_html("u", "p", PROJECTIONS, session=_service(tmp_path))

    assert context.added == [_browser_cookie(LOGGED_IN, ".establishtherun.com")]


def test_browser_sign_in_is_saved_for_the_next_requests_run(monkeypatch, tmp_path) -> None:
    context = _Context([_browser_cookie(LOGGED_IN)])
    _install(monkeypatch, _Page(context))
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    service = _service(tmp_path)

    update = EtrProvider(service).check_update(previous_updated_at=None, now=FIXED_NOW)

    assert isinstance(update.outcome, Delivered) and update.outcome.via == "browser"
    next_run = _service(tmp_path)
    monkeypatch.setattr(next_run, "verify_login", lambda: True)
    assert next_run.load_cookies()
    assert next_run.session.cookies.get(LOGGED_IN) == f"v-{LOGGED_IN}"


@pytest.mark.parametrize("failure", ["file", "context"])
def test_a_failed_session_save_keeps_the_projections(monkeypatch, tmp_path, caplog, failure) -> None:
    context = _Context([_browser_cookie(LOGGED_IN)])
    _install(monkeypatch, _Page(context))
    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    service = _service(tmp_path)
    if failure == "file":
        service.COOKIE_FILE = str(tmp_path / "missing" / "cookies.pkl")
    else:

        def closed() -> list[dict[str, Any]]:
            raise PlaywrightError(f"closed {LOGGED_IN}")

        context.cookies = closed
        _install(monkeypatch, _Page(context))

    update = EtrProvider(service).check_update(previous_updated_at=None, now=FIXED_NOW)

    assert isinstance(update.outcome, Delivered)
    assert list(update.outcome.projections.records) == ["Player A"]
    assert "save" in caplog.text and LOGGED_IN not in caplog.text


def test_only_etr_wordpress_cookies_cross_over_with_their_attributes(tmp_path) -> None:
    kept = [
        _browser_cookie(LOGGED_IN, ".establishtherun.com"),
        _browser_cookie("wordpress_sec_abc", "establishtherun.com", path="/wp-admin", expires=-1, secure=False),
        _browser_cookie("wordpress_test_cookie", "www.establishtherun.com", httpOnly=False),
    ]
    dropped = [
        _browser_cookie("cf_clearance", ".establishtherun.com"),
        _browser_cookie("__cf_bm", ".establishtherun.com"),
        _browser_cookie("wordpress_logged_in_other", "example.org"),
        _browser_cookie("wordpress_logged_in_evil", "notestablishtherun.com"),
    ]
    _save_session(_service(tmp_path), *kept, *dropped)

    reader = _service(tmp_path)

    assert sorted(reader.browser_cookies(), key=lambda c: c["name"]) == sorted(kept, key=lambda c: c["name"])
    jar = curl_requests.Cookies()
    for cookie in dropped[:2]:
        jar.set(cookie["name"], "x", domain=cookie["domain"])
    (tmp_path / "cookies.pkl").write_bytes(pickle.dumps((jar, FIXED_NOW.timestamp())))
    assert reader.browser_cookies() == []


def test_unusable_saved_sessions_give_the_browser_nothing_and_stay_on_disk(tmp_path) -> None:
    service = _service(tmp_path)
    cookie_file = tmp_path / "cookies.pkl"
    cookie_file.write_bytes(b"garbage")
    assert service.browser_cookies() == []
    assert cookie_file.read_bytes() == b"garbage"

    _save_session(service, _browser_cookie(LOGGED_IN, expires=int(FIXED_NOW.timestamp()) - 1))
    assert _service(tmp_path).browser_cookies() == []
    _save_session(service, _browser_cookie(LOGGED_IN, expires=-1))
    later = FIXED_NOW + timedelta(seconds=EtrService.COOKIE_EXPIRATION)
    assert _service(tmp_path, lambda: later).browser_cookies() == []


def test_a_browser_without_a_login_cookie_leaves_the_saved_session(tmp_path) -> None:
    service = _service(tmp_path)
    _save_session(service, _browser_cookie(LOGGED_IN))
    before = (tmp_path / "cookies.pkl").read_bytes()

    _save_session(_service(tmp_path), _browser_cookie("wordpress_test_cookie"))

    assert (tmp_path / "cookies.pkl").read_bytes() == before


def test_a_read_only_session_is_not_written_after_a_sign_in(monkeypatch, tmp_path) -> None:
    context = _Context([_browser_cookie(LOGGED_IN)])
    _install(monkeypatch, _Page(context))

    browser_login.fetch_projections_html("u", "p", PROJECTIONS, session=_service(tmp_path), save_sign_in=False)

    assert not (tmp_path / "cookies.pkl").exists()


@pytest.mark.parametrize("has_box", [True, False])
def test_browser_login_ticks_remember_me_when_the_form_has_it(has_box) -> None:
    class Form(_Page):
        def locator(self, selector):
            return super().locator(selector) if selector != "#rememberme" else SimpleNamespace(count=lambda: has_box)

    page = Form(_Context())

    browser_login.log_in(page, "u", "p")

    assert page.checked == (["#rememberme"] if has_box else [])


def test_a_rejected_saved_session_logs_one_line_without_secrets(monkeypatch, tmp_path, caplog) -> None:
    clock = FakeClock(FIXED_NOW)
    service = _service(tmp_path, clock)
    _save_session(service, _browser_cookie(LOGGED_IN))
    clock.now += timedelta(minutes=95, seconds=30)
    response = curl_requests.Response()
    response.status_code = 403
    response.headers["cf-mitigated"] = "challenge"
    response.url = "https://establishtherun.com/wp-login.php?redirect_to=secret-query"
    response.content = b'<form id="loginform">secret-page-text <input name="pwd"></form>'
    reader = _service(tmp_path, clock)
    monkeypatch.setattr(reader.session, "get", lambda *_a, **_k: response)

    with caplog.at_level(logging.INFO):
        assert reader.load_cookies() is False

    assert [record.getMessage() for record in caplog.records] == [
        (
            "ETR rejected the saved session: status=403 category=cloudflare_challenge "
            "cf_mitigated=True age_minutes=95 login_form=True"
        )
    ]
    for secret in ("secret", LOGGED_IN, "http", "wp-login"):
        assert secret not in caplog.text


def test_an_accepted_session_logs_no_rejection(monkeypatch, tmp_path, caplog) -> None:
    _save_session(_service(tmp_path), _browser_cookie(LOGGED_IN))
    reader = _service(tmp_path)
    response = SimpleNamespace(status_code=200, text="You are logged in to ETR", headers={})
    monkeypatch.setattr(reader.session, "get", lambda *_a, **_k: cast(Any, response))

    assert reader.load_cookies()
    assert "rejected" not in caplog.text
