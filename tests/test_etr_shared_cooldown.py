"""The shared ETR cooldown (#218, amends #187 story 12): one cooldown gates the requests login, the requests GET
and the browser fallback; a failed requests login starts it even when the browser then succeeds."""

import json
from datetime import timedelta

import pytest

from nba_sheet.services.etr_alerts import RECOVERED
from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, LOGIN_FAILED, EtrCooldown
from nba_sheet.services.implementations.etr.browser_login import BrowserResponse
from nba_sheet.services.slate_window import SlateWindow
from tests.etr_helpers import PREVIOUS, SIGN_IN, T0, EtrRun, FakeClock

pytestmark = pytest.mark.usefixtures("frozen_now")


@pytest.fixture
def run(tmp_path, monkeypatch):
    return EtrRun(tmp_path, monkeypatch)


@pytest.fixture
def slate_run(tmp_path, monkeypatch):
    """A run whose clock is inside the slate window, where alerts are sent."""
    window = SlateWindow(first_tip=T0 - timedelta(hours=1), last_tip=T0 + timedelta(hours=5))
    return EtrRun(tmp_path, monkeypatch, lambda _now: window)


def test_login_failure_with_browser_success_starts_cooldown_and_returns_browser_projections(run) -> None:
    check = run.invoke()
    assert isinstance(check.etr_response, BrowserResponse)
    assert check.etr_projections is not None
    assert list(check.etr_projections.records) == ["Player A"]
    assert run.etr.gets == 0  # the requests GET needs a login
    assert run.browser_starts == 1
    state = run.state()
    assert state["failure_count"] == 1
    assert state["last_category"] == LOGIN_FAILED
    assert run.until() == T0 + timedelta(hours=1)


def test_browser_is_not_started_while_the_cooldown_is_active(run) -> None:
    run.invoke()
    run.clock.now = T0 + timedelta(minutes=30)
    check = run.invoke()
    assert (run.etr.logins, run.etr.gets, run.browser_starts) == (1, 0, 1)
    assert check.etr_response is None
    assert check.last_updated_on_etr == PREVIOUS  # previous cache kept


def test_login_failure_cooldown_steps_one_two_four_hours(run) -> None:
    for hours in (1, 2, 4, 4):
        run.invoke()
        assert run.until() - run.clock.now == timedelta(hours=hours)
        run.clock.now = run.until()
    assert (run.etr.logins, run.browser_starts) == (4, 4)


def test_browser_failing_after_login_failure_counts_one_failure_with_the_browser_category(run) -> None:
    run.browser_html = SIGN_IN
    run.invoke()
    state = run.state()
    assert state["failure_count"] == 1
    assert state["last_category"] == "sign_in_required"
    assert run.until() == T0 + timedelta(hours=1)


def test_block_page_from_the_login_uses_the_block_cooldown_without_the_browser(run) -> None:
    run.etr.blocked = True
    run.invoke()
    assert run.browser_starts == 0
    assert run.state()["last_category"] == ACCOUNT_BLOCKED
    assert run.until() == T0 + timedelta(hours=4)


def test_requests_success_clears_the_cooldown(run) -> None:
    run.invoke()
    run.clock.now = run.until()
    run.etr.login_ok = True
    check = run.invoke()
    assert not isinstance(check.etr_response, BrowserResponse)
    assert run.browser_starts == 1  # only the first run's fallback
    state = run.state()
    assert (state["failure_count"], state["do_not_contact_before"], state["last_category"]) == (0, None, None)


def test_browser_success_after_a_working_login_does_not_clear_the_cooldown(run) -> None:
    run.invoke()
    run.clock.now = run.until()
    run.etr.login_ok = True
    run.etr.page = SIGN_IN  # the requests GET is unusable, so the browser supplies the projections
    check = run.invoke()
    assert isinstance(check.etr_response, BrowserResponse)
    assert run.state()["failure_count"] == 1


def test_lock_held_after_login_failure_keeps_the_login_cooldown(run) -> None:
    run.lock_held = True
    run.invoke()
    assert run.browser_starts == 0
    assert run.state()["last_category"] == LOGIN_FAILED


def test_lock_held_after_alert_is_not_a_delivery(slate_run) -> None:
    slate_run.browser_html = SIGN_IN
    slate_run.invoke()
    assert len(slate_run.sent) == 1
    slate_run.clock.now = slate_run.until()
    slate_run.lock_held = True
    slate_run.invoke()
    assert len(slate_run.sent) == 1  # no recovery
    assert slate_run.state()["alerted"] is True


def test_login_failure_with_browser_success_and_no_prior_alert_sends_nothing(slate_run) -> None:
    slate_run.invoke()
    assert slate_run.state()["last_category"] == LOGIN_FAILED
    assert slate_run.sent == []


def test_cooldown_skipped_run_after_browser_delivery_sends_nothing_until_a_later_failure(slate_run) -> None:
    slate_run.invoke()  # login fails, the browser delivers
    assert slate_run.state()["browser_delivered"] is True
    slate_run.clock.now = T0 + timedelta(minutes=10)
    assert slate_run.invoke().etr_response is None  # skipped by the shared cooldown
    assert slate_run.sent == []
    slate_run.clock.now = slate_run.until()
    slate_run.browser_html = SIGN_IN
    slate_run.invoke()  # the browser now fails
    assert slate_run.state()["browser_delivered"] is False
    assert len(slate_run.sent) == 1
    assert "ETR is failing" in slate_run.sent[0]


def test_browser_delivery_after_a_failing_alert_sends_recovered_once_and_keeps_the_cooldown(slate_run) -> None:
    slate_run.browser_html = SIGN_IN
    slate_run.invoke()
    assert len(slate_run.sent) == 1
    assert "ETR is failing" in slate_run.sent[0]
    assert slate_run.state()["alerted"] is True

    slate_run.browser_html = slate_run.etr.page  # the browser now delivers; the requests login still fails
    slate_run.clock.now = slate_run.until()
    slate_run.invoke()
    assert slate_run.sent[1:] == [RECOVERED]
    state = slate_run.state()
    assert state["failure_count"] > 0
    assert state["do_not_contact_before"] is not None
    assert state["last_category"] == LOGIN_FAILED
    assert (state["alerted"], state["stale_alerted_slate"], state["failing_alerted_slate"]) == (False, None, None)

    slate_run.clock.now = slate_run.until()
    slate_run.invoke()
    assert slate_run.sent[1:] == [RECOVERED]  # a further browser success sends nothing


def test_pre_tip_attempt_overrides_the_shared_cooldown_once(tmp_path, monkeypatch) -> None:
    first = T0 + timedelta(minutes=10)
    window = SlateWindow(first_tip=first, last_tip=first + timedelta(hours=4))
    run = EtrRun(tmp_path, monkeypatch, lambda _now: window)
    run.clock.now = T0 - timedelta(minutes=20)
    run.invoke()  # login failure inside the slate window, before the pre-tip window, starts a cooldown
    assert run.browser_starts == 1
    run.clock.now = T0 - timedelta(minutes=4)
    assert run.clock.now < run.until()
    run.invoke()  # pre-tip override: login and browser run despite the cooldown
    assert (run.etr.logins, run.browser_starts) == (2, 2)
    assert run.state()["pre_tip_attempt_slate"] == window.slate_key
    run.clock.now = T0 - timedelta(minutes=3)
    run.invoke()  # the override is used up
    assert (run.etr.logins, run.browser_starts) == (2, 2)


def test_state_file_from_before_the_shared_cooldown_loads(run) -> None:
    run.path.write_text(
        json.dumps(
            {
                "version": 1,
                "failure_count": 0,
                "last_category": None,
                "last_attempt_at": None,
                "do_not_contact_before": None,
                "login_failure_count": 3,
                "login_do_not_contact_before": (T0 + timedelta(hours=3)).isoformat(),
            }
        )
    )
    run.invoke()
    assert run.etr.logins == 1


def test_state_file_without_browser_delivered_loads_as_false(tmp_path) -> None:
    path = tmp_path / "etr_cooldown.json"
    path.write_text(json.dumps({"version": 1, "failure_count": 2}))
    cooldown = EtrCooldown(path, FakeClock())
    cooldown.begin()
    assert cooldown.alert_view().state.browser_delivered is False
