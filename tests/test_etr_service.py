import os
import pickle

import pytest
import requests.cookies
from curl_cffi import requests as curl_requests

from nba_sheet.services.implementations.etr_service import EtrService
from tests.clock_lock import FIXED_NOW


def _response(text: str) -> curl_requests.Response:
    response = curl_requests.Response()
    response.status_code = 200
    response.content = text.encode()
    return response


def test_etr_service_load_cookies_valid(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()  # the type the old requests-based code pickled
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, FIXED_NOW.timestamp()), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is True
    assert service.is_logged_in is True


def test_etr_service_load_cookies_expired(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, FIXED_NOW.timestamp() - service.COOKIE_EXPIRATION - 1), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is False


def test_cookie_verification_allows_another_run_to_save_its_session(tmp_path, monkeypatch) -> None:
    reader = EtrService("u", "p", now=lambda: FIXED_NOW)
    writer = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(reader, "COOKIE_FILE", str(cookie_file))
    monkeypatch.setattr(writer, "COOKIE_FILE", str(cookie_file))
    reader.session.cookies.set("session", "old")
    reader.save_cookies()

    def verify():
        writer.session.cookies.set("session", "new")
        writer.save_cookies()
        return True

    monkeypatch.setattr(reader, "verify_login", verify)
    assert reader.load_cookies()
    assert reader.session.cookies.get("session") == "old"
    with cookie_file.open("rb") as file:
        cookies, _ = pickle.load(file)
    assert cookies.get("session") == "new"


def test_cookie_reader_keeps_using_the_old_snapshot_during_a_save(tmp_path, monkeypatch) -> None:
    reader = EtrService("u", "p", now=lambda: FIXED_NOW)
    writer = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(reader, "COOKIE_FILE", str(cookie_file))
    monkeypatch.setattr(writer, "COOKIE_FILE", str(cookie_file))
    monkeypatch.setattr(reader, "verify_login", lambda: True)
    writer.session.cookies.set("session", "old")
    writer.save_cookies()
    writer.session.cookies.set("session", "new")
    dump = pickle.dump

    def read_during_save(value, file):
        assert reader.load_cookies()
        assert reader.session.cookies.get("session") == "old"
        dump(value, file)

    monkeypatch.setattr(pickle, "dump", read_during_save)
    writer.save_cookies()

    assert reader.load_cookies()
    assert reader.session.cookies.get("session") == "new"


def test_etr_service_load_cookies_empty_file(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    assert service.load_cookies() is False
    assert not os.path.exists(cookie_file)


def test_etr_service_default_logger_name() -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    assert service.logger.name == "services.etr.cookie_session"


def test_etr_cookie_logs_use_service_logger(caplog, tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    with caplog.at_level("INFO"):
        service.load_cookies()

    assert any(record.name == "services.etr.cookie_session" for record in caplog.records)


def test_etr_login_initializes_wordpress_test_cookie(monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    monkeypatch.setattr(service, "load_cookies", lambda: False)
    saved = []
    monkeypatch.setattr(service, "save_cookies", lambda: saved.append(True))
    authenticated = False

    def get(url, headers=None, allow_redirects=False):
        assert not allow_redirects
        response = _response("")
        if url == service.login_url:
            if headers and headers.get("Cache-Control") == "no-cache":
                service.session.cookies.set("wordpress_test_cookie", "WP Cookie check")
            response.content = b"<form id='loginform'></form>"
        else:
            response.content = b"You are logged in to ETR" if authenticated else b"Log In"
        return response

    def post(url, data, allow_redirects):
        nonlocal authenticated
        authenticated = service.session.cookies.get("wordpress_test_cookie") == "WP Cookie check"
        response = _response("Logged in" if authenticated else "Cookies are blocked or not supported by your browser.")
        return response

    monkeypatch.setattr(service.session, "get", get)
    monkeypatch.setattr(service.session, "post", post)

    service.login()

    assert service.is_logged_in
    assert saved == [True]


class _Session:
    def __init__(self, account_text: str) -> None:
        self.account_text = account_text
        self.cookies = curl_requests.Cookies()

    def get(self, url, **_kwargs):
        return type("R", (), {"text": self.account_text if "my-account" in url else ""})()

    def post(self, *_args, **_kwargs):
        return type("R", (), {"text": ""})()


def _login_service(monkeypatch, tmp_path, account_text: str) -> EtrService:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    monkeypatch.setattr(service, "COOKIE_FILE", str(tmp_path / "none.pkl"))
    monkeypatch.setattr(service, "session", _Session(account_text))
    return service


def test_login_flags_a_block_page_on_the_account_check(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "We’ve noticed unusually high activity on this account.")
    service.login()
    assert service.is_logged_in is False
    assert service.account_blocked is True


@pytest.mark.parametrize(
    ("status", "html", "category"),
    [(429, "", "rate_limited"), (403, "Unusually high activity on this account", "account_blocked")],
)
def test_terminal_login_form_response_prevents_submission(monkeypatch, tmp_path, status, html, category) -> None:
    service = _login_service(monkeypatch, tmp_path, "")
    response = _response(html)
    response.status_code = status
    calls = []

    def get(url, **_kwargs):
        calls.append(("GET", url))
        return response

    def post(url, **_kwargs):
        calls.append(("POST", url))
        return response

    monkeypatch.setattr(service.session, "get", get)
    monkeypatch.setattr(service.session, "post", post)
    service.login()

    assert calls == [("GET", service.login_url)]
    assert service.terminal_failure == category


def test_login_without_a_block_page_is_not_flagged(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "<html>wp-login</html>")
    service.login()
    assert service.account_blocked is False


def test_blocked_redirect_response_prevents_following_its_location(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "")
    response = _response("Unusually high activity on this account")
    response.status_code = 302
    response.headers["location"] = "/wp-admin/"
    calls = []

    def get(url, **kwargs):
        calls.append(("GET", url, kwargs["allow_redirects"]))
        return response

    monkeypatch.setattr(service.session, "get", get)
    service.login()

    assert calls == [("GET", service.login_url, False)]
    assert service.account_blocked


def test_login_post_follows_normal_302_with_get(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "")
    saved = []
    monkeypatch.setattr(service, "save_cookies", lambda: saved.append(True))
    redirect = _response("")
    redirect.status_code = 302
    redirect.headers["location"] = "/wp-admin/"
    calls = []

    def get(url, **kwargs):
        calls.append(("GET", url, kwargs["allow_redirects"]))
        return _response("You are logged in to ETR" if url == service.account_url else "")

    def post(url, **kwargs):
        calls.append(("POST", url, kwargs["allow_redirects"]))
        return redirect

    monkeypatch.setattr(service.session, "get", get)
    monkeypatch.setattr(service.session, "post", post)
    service.login()

    assert calls == [
        ("GET", service.login_url, False),
        ("POST", service.login_url, False),
        ("GET", "https://establishtherun.com/wp-admin/", False),
        ("GET", service.account_url, False),
    ]
    assert service.is_logged_in and saved == [True]


def test_etr_session_impersonates_chrome() -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    assert isinstance(service.session, curl_requests.Session)
    assert service.session.impersonate == "chrome"


def test_login_success_and_failure_with_a_fake_transport(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "You are logged in to ETR")
    saved = []
    monkeypatch.setattr(service, "save_cookies", lambda: saved.append(True))
    service.login()
    assert service.is_logged_in is True and saved == [True]

    failed = _login_service(monkeypatch, tmp_path, "Log In")
    failed.login()
    assert failed.is_logged_in is False


def test_cloudflare_challenge_page_is_not_a_login(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "<html><title>Just a moment...</title></html>")
    service.login()
    assert service.is_logged_in is False
    assert service.account_blocked is False


def test_cookies_round_trip_with_the_impersonating_client(tmp_path, monkeypatch) -> None:
    cookie_file = str(tmp_path / "cookies.pkl")
    first = EtrService("u", "p", now=lambda: FIXED_NOW)
    monkeypatch.setattr(first, "COOKIE_FILE", cookie_file)
    first.session.cookies.set("wordpress_logged_in_x", "token", domain="establishtherun.com")
    first.save_cookies()

    second = EtrService("u", "p", now=lambda: FIXED_NOW)
    monkeypatch.setattr(second, "COOKIE_FILE", cookie_file)
    monkeypatch.setattr(second, "verify_login", lambda: True)

    assert second.load_cookies() is True
    assert second.session.cookies.get("wordpress_logged_in_x") == "token"


def test_old_requests_pickle_loads_into_the_new_session(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("wordpress_logged_in_x", "old", domain="establishtherun.com")
    cookie_file.write_bytes(pickle.dumps((jar, FIXED_NOW.timestamp())))
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is True
    assert service.session.cookies.get("wordpress_logged_in_x") == "old"


@pytest.mark.parametrize("payload", [{"a": "b"}, (["not", "a", "jar"], FIXED_NOW.timestamp()), b"garbage"])
def test_incompatible_pickle_is_discarded_without_crashing(tmp_path, monkeypatch, caplog, payload) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(payload if isinstance(payload, bytes) else pickle.dumps(payload))

    with caplog.at_level("WARNING"):
        assert service.load_cookies() is False

    assert not cookie_file.exists()
    assert "ignored" in caplog.text


def test_a_bug_after_loading_is_not_swallowed_as_a_corrupt_file(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(pickle.dumps((curl_requests.Cookies(), FIXED_NOW.timestamp())))

    def broken() -> bool:
        raise AttributeError("bug in verify_login")

    monkeypatch.setattr(service, "verify_login", broken)

    with pytest.raises(AttributeError):
        service.load_cookies()

    assert cookie_file.exists()
