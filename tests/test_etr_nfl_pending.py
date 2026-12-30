"""An NFL window stays open until it is claimed or the next window starts."""

from datetime import datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.services import etr_nfl, etr_nfl_windows
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.etr_nfl_mini import MINI_WINDOWS
from nba_sheet.services.implementations.etr_service import EtrService
from tests.etr_nfl_helpers import HTML, SHOWDOWN_HTML, showdown_html

EASTERN = ZoneInfo("America/New_York")


def _at(hour, minute=0, day=20):
    """A time in December 2026; the 20th is a Sunday."""
    return datetime(2026, 12, day, hour, minute, tzinfo=EASTERN)


def _window(source, hour, minute=0, day=20):
    return source, _at(hour, minute, day).isoformat()


def _services(nfl_state, when, html=HTML):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=html)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: when))
    services.sheet.get_values_from_range.return_value = []
    return services


def _run(nfl_state, services, when):
    services.etr_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: when)
    etr_nfl.publish_nfl_projections(services, when, state=nfl_state)


@pytest.mark.parametrize(
    ("when", "window"),
    [
        (_at(7, 59), None),
        (_at(8), _window("Main", 8)),
        (_at(8, 59), _window("Main", 8)),
        (_at(9), _window("Main", 9)),
        (_at(16, 59), _window("Main", 15, 45)),
        (_at(17), _window("Showdown", 17)),  # a Showdown window supersedes a Main one
        (_at(19, 29), _window("Showdown", 17)),
        (_at(19, 30), _window("Showdown", 19, 30)),
        (_at(19, 59), _window("Showdown", 19, 30)),
        (_at(20), _window("Showdown", 20)),
        (_at(20, 14), _window("Showdown", 20)),
        (_at(20, 15), None),
        (_at(23, 59), None),
        (_at(0, day=21), None),
        (_at(10, 59, day=21), None),
        (_at(10, 59, day=22), _window("Main", 10, day=22)),
        (_at(11, day=22), _window("Showdown", 11, day=22)),
    ],
)
def test_open_window(when, window):
    assert etr_nfl_windows._scheduled_source(when) == window


def test_a_held_window_is_fetched_on_the_first_run_after_the_hold_ends(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)
    assert EtrCooldown(nfl_state.cooldown_path, lambda: _at(18, 10)).record_independent_failure("rate_limited")
    hold = EtrCooldown(nfl_state.cooldown_path, lambda: _at(18, 10)).independent_contact_hold()
    assert hold is not None
    assert hold.until is not None
    ends = hold.until.astimezone(EASTERN)
    assert _at(19) < ends < _at(19, 30), ends
    services = _services(nfl_state, _at(19), SHOWDOWN_HTML)

    _run(nfl_state, services, ends - timedelta(minutes=1))
    services.etr_service.get.assert_not_called()

    _run(nfl_state, services, ends)
    services.etr_service.get.assert_called_once()
    minutes = (ends - _at(17)) // timedelta(minutes=1)
    late = f"ETR NFL Showdown fetch running late: scheduled={_at(17).isoformat()} minutes_late={minutes}"
    assert [r.getMessage() for r in caplog.records].count(late) == 1


def test_an_on_time_run_logs_no_lateness(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)

    _run(nfl_state, _services(nfl_state, _at(8)), _at(8, 4))

    assert "running late" not in caplog.text


def test_a_claimed_window_costs_nothing_on_later_runs(nfl_state, caplog, monkeypatch):
    services = _services(nfl_state, _at(8))
    _run(nfl_state, services, _at(8))
    caplog.clear()
    caplog.set_level("DEBUG")
    later = Mock()
    for lock in ("attempt_lock", "browser_lock"):
        monkeypatch.setattr(etr_nfl.NflState, lock, Mock(side_effect=AssertionError(lock)))

    etr_nfl.publish_nfl_projections(later, _at(8, 30), state=nfl_state)

    assert [call[0] for call in later.mock_calls] == ["etr_status.report_nfl"]  # the status file is still refreshed
    assert caplog.records == []


@pytest.mark.parametrize("outcome", ["failed sign-in", "429", "unposted page"])
def test_a_claimed_attempt_is_never_retried(nfl_state, outcome):
    service = EtrService("user", "password", now=lambda: _at(8))
    service.session = Mock()
    service.login = Mock()  # leaves is_logged_in False
    service.is_logged_in = outcome != "failed sign-in"
    body = showdown_html([{"message": "Projections are not available yet"}]) if outcome == "unposted page" else ""
    status = 429 if outcome == "429" else 200
    service.session.get.return_value = Mock(status_code=status, text=body, headers={}, url="https://example.test/")
    services = Mock(etr_service=service, etr_cooldown=None)
    when = _at(17) if outcome == "unposted page" else _at(8)

    _run(nfl_state, services, when)
    service.terminal_failure = None  # a later run is a new process
    _run(nfl_state, services, when + timedelta(minutes=59))

    assert service.login.call_count == (1 if outcome == "failed sign-in" else 0)
    assert service.session.get.call_count == (0 if outcome == "failed sign-in" else 1)


@pytest.mark.parametrize("start", [_at(8), _at(17)])
def test_a_missed_window_does_not_carry_over_to_the_next_day(nfl_state, start):
    services = _services(nfl_state, start)
    for when in (start + timedelta(days=1) - timedelta(hours=9), _at(0, day=21), _at(9, day=21)):
        _run(nfl_state, services, when)

    services.etr_service.get.assert_not_called()


def test_a_simulated_sunday_makes_one_attempt_per_window(nfl_state):
    services = _services(nfl_state, _at(0))
    windows = len(etr_nfl_windows._MAIN_WINDOWS[6]) + len(etr_nfl_windows._SHOWDOWN_WINDOWS[6]) + len(MINI_WINDOWS[6])

    for run in range(24 * 12):
        when = _at(0) + timedelta(minutes=5 * run)
        services.etr_service.get.return_value = Mock(text=HTML if when < _at(17) else showdown_html([{"message": "x"}]))
        try:
            _run(nfl_state, services, when)
        except ValueError:
            pass  # a placeholder page that fails to parse still spends its window

    assert services.etr_service.get.call_count == windows == 10
