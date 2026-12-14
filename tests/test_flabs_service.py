import os
import pickle

import requests
import requests.cookies

from nba_sheet.services.implementations.flabs_service import FlabsService
from tests.clock_lock import FIXED_NOW


def test_flabs_service_load_cookies_valid(tmp_path, monkeypatch):
    service = FlabsService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, FIXED_NOW.timestamp()), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is True
    assert service.is_logged_in is True


def test_flabs_service_load_cookies_expired(tmp_path, monkeypatch):
    service = FlabsService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, FIXED_NOW.timestamp() - service.COOKIE_EXPIRATION - 1), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is False


def test_flabs_service_load_cookies_empty_file(tmp_path, monkeypatch):
    service = FlabsService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    assert service.load_cookies() is False
    assert not os.path.exists(cookie_file)


def test_flabs_service_default_logger_name() -> None:
    service = FlabsService("u", "p", now=lambda: FIXED_NOW)
    assert service.logger.name == "services.flabs.cookie_session"


def test_flabs_cookie_logs_use_service_logger(caplog, tmp_path, monkeypatch) -> None:
    service = FlabsService("u", "p", now=lambda: FIXED_NOW)
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    with caplog.at_level("INFO"):
        service.load_cookies()

    assert any(record.name == "services.flabs.cookie_session" for record in caplog.records)
