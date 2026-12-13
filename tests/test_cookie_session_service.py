import logging
import pickle

import pytest

from nba_sheet.services.cookie_session_service import CookieSessionService


class _Service(CookieSessionService):
    COOKIE_EXPIRATION = 3600

    def verify_login(self) -> bool:
        return True


@pytest.mark.parametrize("error", [pickle.PicklingError("nope"), ValueError("bad"), RecursionError("deep")])
def test_save_cookies_logs_pickling_failures_instead_of_raising(monkeypatch, tmp_path, caplog, error) -> None:
    service = _Service()
    service.COOKIE_FILE = str(tmp_path / "cookies.pkl")

    def boom(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(pickle, "dump", boom)

    with caplog.at_level(logging.ERROR):
        service.save_cookies()

    assert [(r.name, r.levelname, r.getMessage()) for r in caplog.records] == [
        ("nba_sheet.services.cookie_session_service", "ERROR", f"Failed to save cookies: {error}")
    ]
