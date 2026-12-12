import os
import pickle
import time

import requests
import requests.cookies

from nba_sheet.services.implementations.etr_service import EtrService


def test_etr_service_load_cookies_valid(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, time.time()), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is True
    assert service.is_logged_in is True


def test_etr_service_load_cookies_expired(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, time.time() - service.COOKIE_EXPIRATION - 1), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is False


def test_etr_service_load_cookies_empty_file(tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    assert service.load_cookies() is False
    assert not os.path.exists(cookie_file)


def test_etr_service_default_logger_name() -> None:
    service = EtrService("u", "p")
    assert service.logger.name == "services.etr.cookie_session"


def test_etr_cookie_logs_use_service_logger(caplog, tmp_path, monkeypatch) -> None:
    service = EtrService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    with caplog.at_level("INFO"):
        service.load_cookies()

    assert any(record.name == "services.etr.cookie_session" for record in caplog.records)


def test_etr_login_initializes_wordpress_test_cookie(monkeypatch) -> None:
    service = EtrService("u", "p")
    monkeypatch.setattr(service, "load_cookies", lambda: False)
    saved = []
    monkeypatch.setattr(service, "save_cookies", lambda: saved.append(True))
    authenticated = False

    def get(url, headers=None):
        response = requests.Response()
        response.status_code = 200
        if url == service.login_url:
            if headers and headers.get("Cache-Control") == "no-cache":
                service.session.cookies.set("wordpress_test_cookie", "WP Cookie check")
            response._content = b"<form id='loginform'></form>"
        else:
            response._content = b"You are logged in to ETR" if authenticated else b"Log In"
        return response

    def post(url, data, allow_redirects):
        nonlocal authenticated
        authenticated = service.session.cookies.get("wordpress_test_cookie") == "WP Cookie check"
        response = requests.Response()
        response.status_code = 200
        response._content = b"Logged in" if authenticated else b"Cookies are blocked or not supported by your browser."
        return response

    monkeypatch.setattr(service.session, "get", get)
    monkeypatch.setattr(service.session, "post", post)

    service.login()

    assert service.is_logged_in
    assert saved == [True]


class _Session:
    def __init__(self, account_text: str) -> None:
        self.account_text = account_text
        self.cookies = requests.cookies.RequestsCookieJar()

    def get(self, url, **_kwargs):
        return type("R", (), {"text": self.account_text if "my-account" in url else ""})()

    def post(self, *_args, **_kwargs):
        return type("R", (), {"text": ""})()


def _login_service(monkeypatch, tmp_path, account_text: str) -> EtrService:
    service = EtrService("u", "p")
    monkeypatch.setattr(service, "COOKIE_FILE", str(tmp_path / "none.pkl"))
    monkeypatch.setattr(service, "session", _Session(account_text))
    return service


def test_login_flags_a_block_page_on_the_account_check(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "We’ve noticed unusually high activity on this account.")
    service.login()
    assert service.is_logged_in is False
    assert service.account_blocked is True


def test_login_without_a_block_page_is_not_flagged(monkeypatch, tmp_path) -> None:
    service = _login_service(monkeypatch, tmp_path, "<html>wp-login</html>")
    service.login()
    assert service.account_blocked is False
