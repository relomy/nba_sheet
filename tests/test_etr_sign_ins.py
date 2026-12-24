import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from nba_sheet import config
from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.etr_sign_ins import DAILY_LIMITS, take_sign_in
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, terminal_category
from nba_sheet.services.implementations.etr_service import ETR_HTTP_ERRORS, EtrService
from nba_sheet.services.run_setup import login_etr
from nba_sheet.services.slate_window import SlateWindow
from tests.etr_nfl_helpers import NOW

# 2026-12-24 12:00 in New York.
NOON = datetime(2026, 12, 24, 17, 0, tzinfo=UTC)


def _use_up(sport, now=NOON):
    assert [take_sign_in(sport, now) for _ in range(DAILY_LIMITS[sport])] == [True] * DAILY_LIMITS[sport]


def _service(monkeypatch, tmp_path, now=NOON):
    service = EtrService("user", "password", now=lambda: now)
    monkeypatch.setattr(service, "COOKIE_FILE", str(tmp_path / "cookies.pkl"))
    service.session = Mock()
    return service


@pytest.mark.parametrize(("sport", "other"), [("nba", "nfl"), ("nfl", "nba")])
def test_each_sport_has_its_own_daily_limit(sport, other):
    _use_up(sport)
    assert not take_sign_in(sport, NOON)
    assert take_sign_in(other, NOON)


def test_the_limit_resets_at_eastern_midnight_not_utc_midnight():
    evening = datetime(2026, 12, 24, 23, 0, tzinfo=UTC)
    _use_up("nfl", evening)
    assert not take_sign_in("nfl", evening + timedelta(hours=5, minutes=59))  # 23:59 in New York
    assert take_sign_in("nfl", evening + timedelta(hours=6))


@pytest.mark.parametrize("text", ["", "[]", "not json", '{"date": "2026-12-24", "nba": "3", "nfl": 0}'])
def test_an_unreadable_count_stops_sign_ins_for_the_day_only(text):
    config.etr_sign_ins_path().write_text(text)
    assert not take_sign_in("nba", NOON)
    assert not take_sign_in("nfl", NOON)
    assert take_sign_in("nba", NOON + timedelta(days=1))


def test_a_count_that_cannot_be_saved_stops_the_sign_in(monkeypatch, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("NBA_SHEET_ETR_SIGN_INS_FILE", str(tmp_path / "file" / "count.json"))
    assert not take_sign_in("nba", NOON)


def test_requests_sign_in_at_the_limit_sends_nothing_and_is_not_a_failure(monkeypatch, tmp_path):
    _use_up("nba")
    service = _service(monkeypatch, tmp_path)
    cooldown = EtrCooldown(tmp_path / "cooldown.json", lambda: NOON)
    decision = cooldown.begin()

    _, after = login_etr(
        "user", "password", Mock(), decision, cooldown, lambda: NOON, service_factory=lambda *_a, **_kw: service
    )

    assert (service.is_logged_in, service.sign_in_capped, after) == (False, True, decision)
    service.session.get.assert_not_called()
    service.session.post.assert_not_called()
    assert not cooldown.contact_hold_active()


def test_browser_sign_in_at_the_limit_never_loads_the_login_form(monkeypatch):
    monkeypatch.setattr(browser_login, "_now", lambda: NOON)
    _use_up("nba")
    page = Mock()
    with pytest.raises(browser_login.EtrSignInCappedError):
        browser_login.log_in(page, "user", "password")
    page.goto.assert_not_called()


def test_the_limit_is_recorded_without_a_hold(tmp_path):
    cooldown = EtrCooldown(tmp_path / "cooldown.json", lambda: NOON)
    cooldown.begin()
    cooldown.record_failure(EtrPageCategory.SIGN_IN_CAPPED)
    state = json.loads((tmp_path / "cooldown.json").read_text())
    assert (state["failure_count"], state["last_category"]) == (1, "sign_in_capped")
    assert state["do_not_contact_before"] is None


def test_repeated_runs_at_the_limit_do_not_lengthen_later_cooldowns(tmp_path):
    for _ in range(50):
        cooldown = EtrCooldown(tmp_path / "cooldown.json", lambda: NOON)
        cooldown.begin()
        cooldown.record_failure(EtrPageCategory.SIGN_IN_CAPPED)
    assert json.loads((tmp_path / "cooldown.json").read_text())["failure_count"] == 1


def test_a_long_run_of_failures_still_waits_the_cap(tmp_path):
    path = tmp_path / "cooldown.json"
    path.write_text(json.dumps({"version": 1, "failure_count": 500}))
    cooldown = EtrCooldown(path, lambda: NOON)
    cooldown.begin()
    assert cooldown.record_failure("error")
    assert datetime.fromisoformat(json.loads(path.read_text())["do_not_contact_before"]) == NOON + timedelta(hours=4)


def test_nfl_signs_in_from_its_own_share_after_nba_reached_its_limit(monkeypatch, tmp_path, nfl_state):
    _use_up("nba", NOW)
    service = _service(monkeypatch, tmp_path, NOW)
    service.session.get.return_value = SimpleNamespace(status_code=200, text="", headers={})
    service.session.post.return_value = SimpleNamespace(status_code=200, text="", headers={})
    service.login()
    assert service.sign_in_capped
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)

    etr_nfl.publish_nfl_projections(Mock(etr_service=service, etr_cooldown=cooldown), NOW, state=nfl_state)

    service.session.post.assert_called_once()  # the NFL credentials; the page never confirms them
    assert cooldown.contact_hold_active()  # a failed NFL sign-in starts the shared cooldown


def test_nfl_at_its_limit_sends_nothing_and_holds_nothing(monkeypatch, tmp_path, nfl_state):
    _use_up("nfl", NOW)
    service = _service(monkeypatch, tmp_path, NOW)
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)

    etr_nfl.publish_nfl_projections(Mock(etr_service=service, etr_cooldown=cooldown), NOW, state=nfl_state)

    service.session.get.assert_not_called()
    service.session.post.assert_not_called()
    assert not cooldown.contact_hold_active()


@pytest.mark.parametrize("status", [200, 403, 503])
def test_lockout_page_is_a_block_whatever_its_status(status):
    assert terminal_category(status, "<p>You are temporarily locked out</p>") is EtrPageCategory.LOCKED_OUT


def test_a_lockout_answer_to_the_sign_in_stops_the_run_and_starts_the_cap(monkeypatch, tmp_path):
    service = _service(monkeypatch, tmp_path)
    service.session.get.return_value = SimpleNamespace(status_code=200, text="", headers={})
    service.session.post.return_value = SimpleNamespace(
        status_code=503, text="You are temporarily locked out", headers={}
    )
    cooldown = EtrCooldown(tmp_path / "cooldown.json", lambda: NOON)

    _, decision = login_etr(
        "user", "password", Mock(), cooldown.begin(), cooldown, lambda: NOON, lambda *_a, **_kw: service
    )

    assert (decision.allowed, decision.category) == (False, "locked_out")
    assert decision.until == NOON + timedelta(hours=4)


def test_a_lockout_during_the_slate_keeps_the_slate_cap(tmp_path):
    slate = SlateWindow(NOON - timedelta(minutes=10), NOON + timedelta(hours=8))
    cooldown = EtrCooldown(tmp_path / "cooldown.json", lambda: NOON, lambda _: slate)
    cooldown.begin()
    cooldown.record_failure("locked_out")
    assert cooldown.peek().until == NOON + timedelta(minutes=30)


@pytest.mark.parametrize("later", ["record_independent_failure", "record_outside_failure"])
def test_a_later_block_never_shortens_a_longer_hold(tmp_path, later):
    path = tmp_path / "cooldown.json"
    until = NOON + timedelta(hours=4)
    state = {"version": 1, "last_category": "account_blocked", "do_not_contact_before": until.isoformat()}
    path.write_text(json.dumps(state))
    assert getattr(EtrCooldown(path, lambda: NOON), later)("rate_limited")
    after = json.loads(path.read_text())
    assert (after["last_category"], after["do_not_contact_before"]) == ("account_blocked", until.isoformat())


@pytest.mark.parametrize("status", [307, 308])
def test_a_redirect_never_sends_the_credentials_twice(monkeypatch, tmp_path, status):
    service = _service(monkeypatch, tmp_path)
    service.session.get.return_value = SimpleNamespace(status_code=200, text="", headers={})
    service.session.post.return_value = SimpleNamespace(
        status_code=status, text="", headers={"location": "https://establishtherun.com/wp-login.php"}
    )
    with pytest.raises(ETR_HTTP_ERRORS):
        service.login()
    service.session.post.assert_called_once()


@pytest.mark.parametrize("signed_in", [False, True])
def test_nfl_timeout_starts_the_cooldown_only_after_a_counted_sign_in(monkeypatch, tmp_path, nfl_state, signed_in):
    service = _service(monkeypatch, tmp_path, NOW)
    if not signed_in:
        monkeypatch.setattr(service, "_read_cookie_file", lambda: ({}, NOW.timestamp()))
    service.session.get.side_effect = OSError("timeout")
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)

    with pytest.raises(OSError, match="timeout"):
        etr_nfl.publish_nfl_projections(Mock(etr_service=service, etr_cooldown=cooldown), NOW, state=nfl_state)

    service.session.post.assert_not_called()
    assert cooldown.contact_hold_active() is signed_in


def test_browser_lockout_page_maps_to_the_locked_out_category():
    page = Mock()
    page.goto.return_value = Mock(status=200)
    page.content.return_value = "You are temporarily locked out"
    with pytest.raises(browser_login.EtrLockedOutError) as raised:
        browser_login.log_in(page, "user", "password")
    assert browser_login.browser_failure_category(raised.value) == "locked_out"
    page.fill.assert_not_called()
