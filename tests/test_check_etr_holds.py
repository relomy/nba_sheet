"""check_etr obeys and records block holds."""

import json
from datetime import timedelta
from unittest.mock import Mock

import pytest

from nba_sheet import config
from nba_sheet.cli import check_etr
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.implementations.etr.browser_login import EtrRateLimitedError
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory
from nba_sheet.services.implementations.etr_service import EtrService
from tests.clock_lock import FIXED_NOW

pytestmark = pytest.mark.usefixtures("frozen_now")


@pytest.fixture
def contact(monkeypatch, tmp_path):
    """Every way the diagnostic reaches ETR."""
    calls = Mock()
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})
    monkeypatch.setattr(check_etr, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(check_etr, "fetch_projections_html", calls.browser)
    monkeypatch.setattr(check_etr, "_chromium_login_cookies", calls.chromium)
    monkeypatch.setattr(EtrService, "login", calls.login)
    monkeypatch.setattr(EtrService, "load_cookies", calls.saved_session)
    monkeypatch.setattr(EtrService, "COOKIE_FILE", str(tmp_path / "cookies_etr.pkl"))
    return calls


def _cooldown():
    return EtrCooldown(config.etr_cooldown_path(), lambda: FIXED_NOW)


@pytest.mark.parametrize("record", ["record_independent_failure", "record_outside_failure"])
@pytest.mark.parametrize("mode", ["default", "sign-in", "chromium", "rendered"])
def test_no_mode_contacts_etr_during_a_block_hold(contact, tmp_path, capsys, mode, record):
    getattr(_cooldown(), record)("rate_limited")
    before = config.etr_cooldown_path().read_bytes()
    run = {
        "default": check_etr.main,
        "sign-in": lambda: check_etr.main(sign_in=True),
        "chromium": lambda: check_etr._check_chromium(None),
        "rendered": lambda: check_etr._check_rendered_html(tmp_path / "page.html"),
    }[mode]

    assert run() == 1

    assert contact.mock_calls == []
    assert json.loads(capsys.readouterr().out)["cooldown"]["category"] == "rate_limited"
    assert config.etr_cooldown_path().read_bytes() == before


def test_an_ordinary_cooldown_does_not_stop_the_check(contact):
    _cooldown().record_outside_failure("unusable_projections")
    check_etr.main()
    contact.saved_session.assert_called_once()
    contact.login.assert_not_called()


def test_a_429_seen_by_the_browser_check_is_recorded_as_a_hold(contact, tmp_path):
    contact.browser.side_effect = EtrRateLimitedError("429")
    assert check_etr._check_rendered_html(tmp_path / "page.html") == 1
    hold = _cooldown().block_hold()
    assert hold is not None
    assert (hold.category, hold.until) == ("rate_limited", FIXED_NOW + timedelta(hours=1))


def test_a_lockout_during_the_sign_in_is_reported_and_recorded(contact, monkeypatch, capsys):
    monkeypatch.setattr(EtrService, "login", lambda self: setattr(self, "terminal_failure", EtrPageCategory.LOCKED_OUT))
    assert check_etr.main(sign_in=True) == 1
    assert json.loads(capsys.readouterr().out)["category"] == "locked_out"
    hold = _cooldown().block_hold()
    assert hold is not None
    assert hold.category == "locked_out"
