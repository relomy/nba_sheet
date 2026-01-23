import os
import pickle
import time

import requests

from services.implementations.flabs_service import FlabsService


def test_flabs_service_load_cookies_valid(tmp_path, monkeypatch) -> None:
    service = FlabsService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, time.time()), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is True
    assert service.is_logged_in is True


def test_flabs_service_load_cookies_expired(tmp_path, monkeypatch) -> None:
    service = FlabsService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    jar = requests.cookies.RequestsCookieJar()
    jar.set("a", "b")
    with open(cookie_file, "wb") as fp:
        pickle.dump((jar, time.time() - service.COOKIE_EXPIRATION - 1), fp)
    monkeypatch.setattr(service, "verify_login", lambda: True)

    assert service.load_cookies() is False


def test_flabs_service_load_cookies_empty_file(tmp_path, monkeypatch) -> None:
    service = FlabsService("u", "p")
    cookie_file = tmp_path / "cookies.pkl"
    monkeypatch.setattr(service, "COOKIE_FILE", str(cookie_file))
    cookie_file.write_bytes(b"")

    assert service.load_cookies() is False
    assert not os.path.exists(cookie_file)
