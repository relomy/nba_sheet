import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.pipeline import run_pipeline
from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.run_setup import fetch_etr_update
from nba_sheet.services.slate_window import ScheduleUnavailable, SlateWindow
from tests.etr_helpers import PROJECTION_HTML
from tests.pipeline_helpers import DepsFactory

NOW = datetime(2026, 12, 19, 10, tzinfo=ZoneInfo("America/New_York"))
HTML = (Path(__file__).parent / "fixtures" / "etr_nfl_main.html").read_text(encoding="utf-8")
SHOWDOWN_HTML = (Path(__file__).parent / "fixtures" / "etr_nfl_showdown.html").read_text(encoding="utf-8")
SHOWDOWN_NOW = datetime(2026, 12, 17, 19, 2, tzinfo=ZoneInfo("America/New_York"))


@pytest.fixture
def nfl_state(tmp_path):
    return etr_nfl.NflState(tmp_path / "etr.json", str(tmp_path / "etr.lock"))


def test_draftkings_main_uses_requests_and_writes_the_dataset_timestamp(nfl_state):
    services = Mock(etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: NOW))
    services.etr_service.is_logged_in = True
    services.etr_service.terminal_failure = None
    services.etr_service.get.return_value = Mock(
        status_code=200, headers={}, text=HTML + '<a href="/wp-login.php?action=logout">Log out</a>'
    )
    services.sheet.get_values_from_range.return_value = []

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.etr_service.get.assert_called_once_with(
        "https://establishtherun.com/draftkings-fanduel-yahoo-projections/"
    )
    body, stamp = services.sheet.write_values_to_sheet_range.call_args_list
    assert body.args == (
        [
            [
                "Player",
                "Pos",
                "Team",
                "Opp",
                "Salary",
                "DK Proj",
                "PTS/$1k",
                "Floor",
                "Ceiling",
                "Small Own%",
                "Large Own%",
            ],
            ["Sample Quarterback", "QB", "KC", "DEN", "8800", "22.5", "2.56", "12", "30", "14.4%", "15.2%"],
        ],
        "A3",
    )
    assert stamp.args == ([["Last Updated", "2026-12-18T00:36:57+00:00"]], "A1:B1")
    assert stamp.kwargs == {"sheet_name": "ETR NFL Projections"}
    assert body.kwargs == {"sheet_name": "ETR NFL Projections"}
    services.sheet.get_values_from_range.assert_called_once_with("A1:B1", sheet_name="ETR NFL Projections")
    services.sheet.clear_sheet_range.assert_called_once_with("A3:Z999", sheet_name="ETR NFL Projections")


def test_nfl_sign_in_response_is_an_auth_failure_without_retry(nfl_state, caplog):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(status_code=200, headers={}, text='<form action="/wp-login.php"></form>')
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    services = Mock(etr_service=etr, etr_cooldown=cooldown)

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)
    etr_nfl.publish_nfl_projections(services, NOW + timedelta(minutes=1), state=nfl_state)

    assert "category=sign_in_required" in caplog.text
    etr.get.assert_called_once()
    etr.login.assert_not_called()
    services.sheet.write_values_to_sheet_range.assert_not_called()
    assert not cooldown.contact_hold_active()


@pytest.mark.parametrize(
    ("status", "body", "category"),
    [(429, "", "rate_limited"), (200, "Unusually high activity on this account", "account_blocked")],
)
def test_nfl_terminal_response_starts_shared_cooldown_even_with_a_stale_nba_attempt(nfl_state, status, body, category):
    current = NOW - timedelta(hours=2)
    first_tip = NOW + timedelta(minutes=10)
    slate = SlateWindow(first_tip=first_tip, last_tip=first_tip + timedelta(hours=2))

    def clock():
        return current

    cooldown = EtrCooldown(nfl_state.cooldown_path, clock, lambda _: slate)
    assert cooldown.begin().allowed
    current = NOW
    service = EtrService("user", "password", now=clock)
    service.is_logged_in = True
    session = Mock()
    service.session = session
    session.get.return_value = Mock(status_code=status, text=body, headers={})
    services = Mock(etr_service=service, etr_cooldown=cooldown)

    etr_nfl.publish_nfl_projections(services, current, state=nfl_state)

    session.get.assert_called_once()
    services.sheet.write_values_to_sheet_range.assert_not_called()
    assert cooldown.contact_hold_active()
    assert not cooldown.peek().allowed
    assert cooldown.peek().category == category


def _unavailable(_now):
    raise ScheduleUnavailable("offline")


@pytest.mark.parametrize(
    ("now", "schedule", "blocked_by_interval"),
    [
        (NOW, lambda t: SlateWindow(t + timedelta(hours=5), t + timedelta(hours=8)), False),
        (NOW, lambda t: SlateWindow(t - timedelta(hours=4), t - timedelta(hours=1)), False),
        (NOW, lambda _: None, False),
        (NOW, _unavailable, False),
        (NOW.replace(hour=12), lambda t: SlateWindow(t + timedelta(hours=2), t + timedelta(hours=5)), True),
    ],
)
def test_nfl_can_use_its_window_when_nba_skips(nfl_state, now, schedule, blocked_by_interval):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: now, schedule, nba_scheduling=True)
    if blocked_by_interval:
        assert cooldown.begin().allowed
    decision = cooldown.begin()
    assert not decision.allowed
    etr = Mock(login_attempted=False, is_logged_in=False, terminal_failure=None)
    etr.login.side_effect = lambda: setattr(etr, "is_logged_in", True)
    etr.get.return_value = Mock(content=HTML, text=HTML)
    services = Mock(etr_service=etr, etr_cooldown=cooldown, etr_decision=decision)
    services.sheet.get_values_from_range.return_value = []

    etr_nfl.publish_nfl_projections(services, now, state=nfl_state)
    etr_nfl.publish_nfl_projections(services, now + timedelta(minutes=1), state=nfl_state)

    etr.login.assert_called_once()
    etr.get.assert_called_once()


@pytest.mark.parametrize("login_attempted", [False, True])
def test_nfl_authentication_failure_skips_projection_without_shared_cooldown(nfl_state, login_attempted):
    etr = Mock(login_attempted=login_attempted, is_logged_in=False, terminal_failure=None)
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    services = Mock(etr_service=etr, etr_cooldown=cooldown)

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    assert etr.login.call_count == (0 if login_attempted else 1)
    etr.get.assert_not_called()
    assert not cooldown.contact_hold_active()


def test_hidden_shared_cooldown_stops_nfl(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW, nba_scheduling=True)
    assert cooldown.record_failure("rate_limited")
    decision = cooldown.begin()
    assert decision.category == "nba_schedule"
    services = Mock(etr_cooldown=cooldown, etr_decision=decision)

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.etr_service.login.assert_not_called()
    services.etr_service.get.assert_not_called()


def test_nfl_respects_a_preexisting_eastern_window_key(nfl_state):
    key = "2026-12-20T12:45:00-05:00"
    path = nfl_state.cooldown_path.with_suffix(".nfl-window.txt")
    path.write_text(key, encoding="utf-8")
    now = datetime(2026, 12, 20, 17, 49, 59, tzinfo=UTC)
    etr = Mock(is_logged_in=True, terminal_failure=None)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: now))

    etr_nfl.publish_nfl_projections(services, now, state=nfl_state)

    etr.get.assert_not_called()
    assert path.read_text(encoding="utf-8") == key


def test_nfl_rechecks_nba_admission_after_authenticating(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    etr = Mock(login_attempted=False, is_logged_in=False, terminal_failure=None)
    services = Mock(etr_cooldown=cooldown, etr_service=etr)
    nba_lock = None

    def log_in():
        nonlocal nba_lock
        etr.is_logged_in = True
        nba_lock = cooldown.contact_lock()
        assert nba_lock is not None

    etr.login.side_effect = log_in
    try:
        etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)
    finally:
        if nba_lock is not None:
            nba_lock.close()

    etr.login.assert_called_once()
    etr.get.assert_not_called()


def test_nfl_cannot_contact_etr_while_an_nba_contact_is_in_flight(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    services = Mock(etr_cooldown=cooldown, etr_decision=cooldown.begin())
    services.etr_service.terminal_failure = None
    services.etr_service.is_logged_in = True
    services.etr_service.get.return_value = Mock(text=HTML)
    services.sheet.get_values_from_range.return_value = []

    lock = cooldown.contact_lock()
    assert lock is not None
    with lock:
        etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.etr_service.get.assert_not_called()


def test_nba_rechecks_a_terminal_nfl_hold_after_its_initial_admission(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    decision = cooldown.begin()
    assert decision.allowed
    nfl_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    nfl_cooldown.record_independent_failure("rate_limited")
    etr = Mock(is_logged_in=True)
    services = Mock(etr_service=etr, etr_cooldown=cooldown, etr_decision=decision)

    update = fetch_etr_update(services, None, logging.getLogger(__name__), NOW)

    assert not update.changed
    etr.get.assert_not_called()
    assert nfl_cooldown.contact_hold_active()


def test_nba_fetch_proceeds_inside_an_in_flight_nfl_contact(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    decision = cooldown.begin()
    assert decision.allowed
    etr = Mock(is_logged_in=True)
    etr.get.return_value = Mock(text=PROJECTION_HTML, status_code=200, headers={})
    services = Mock(etr_service=etr, etr_cooldown=cooldown, etr_decision=decision)
    nfl_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    nfl_etr = Mock(is_logged_in=True, terminal_failure=None)
    nfl_services = Mock(etr_service=nfl_etr, etr_cooldown=nfl_cooldown)
    nfl_services.sheet.get_values_from_range.return_value = []

    def nfl_response(_url):
        update = fetch_etr_update(services, None, logging.getLogger(__name__), NOW)
        assert update.changed
        return Mock(text=HTML)

    nfl_etr.get.side_effect = nfl_response
    etr_nfl.publish_nfl_projections(nfl_services, NOW, state=nfl_state)

    nfl_etr.get.assert_called_once()
    etr.get.assert_called_once()


def test_nba_success_preserves_an_nfl_terminal_hold_written_during_its_fetch(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    decision = cooldown.begin()
    assert decision.allowed
    etr = Mock(is_logged_in=True)
    services = Mock(etr_service=etr, etr_cooldown=cooldown, etr_decision=decision)
    nfl_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)

    def nba_response(_url):
        assert nfl_cooldown.record_independent_failure("rate_limited")
        return Mock(text=PROJECTION_HTML, status_code=200, headers={})

    etr.get.side_effect = nba_response
    assert fetch_etr_update(services, None, logging.getLogger(__name__), NOW).changed
    assert nfl_cooldown.contact_hold_active()


def test_nfl_terminal_hold_written_during_nba_get_stops_browser_fallback(nfl_state):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    etr = Mock(is_logged_in=True)
    services = Mock(etr_service=etr, etr_cooldown=cooldown, etr_decision=cooldown.begin())
    nfl_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    browser_fetch = Mock(side_effect=AssertionError("must respect the new shared hold"))

    def nba_response(_url):
        assert nfl_cooldown.record_independent_failure("rate_limited")
        return Mock(text="<html>wp-login</html>", status_code=200, headers={})

    etr.get.side_effect = nba_response
    assert not fetch_etr_update(
        services,
        None,
        logging.getLogger(__name__),
        NOW,
        fetch_html=browser_fetch,
        lock_path=nfl_state.browser_lock_path,
    ).changed
    browser_fetch.assert_not_called()
    assert nfl_cooldown.contact_hold_active()


def test_stale_nba_alert_write_preserves_the_new_nfl_hold(nfl_state):
    nba_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    assert nba_cooldown.begin().allowed
    nfl_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    assert nfl_cooldown.record_independent_failure("rate_limited")

    assert nba_cooldown.record_alert(alerted=True)

    hold = nba_cooldown.independent_contact_hold()
    assert hold is not None
    assert hold.category == "rate_limited"


def test_same_dataset_timestamp_in_another_offset_leaves_the_sheet_untouched(nfl_state):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=HTML)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: NOW))
    services.sheet.get_values_from_range.return_value = [["Last Updated", "2026-12-17T19:36:57-05:00"]]

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    etr.get.assert_called_once()
    services.sheet.clear_sheet_range.assert_not_called()
    services.sheet.write_values_to_sheet_range.assert_not_called()


@pytest.mark.parametrize(
    "stored",
    ["2026-12-18T00:36:58Z", "Thu, Dec 17, 2026 07:37PM EST", "Thu, Dec 17, 2026 07:37 PM EST"],
)
def test_older_dataset_never_overwrites_existing_utc_or_legacy_timestamp(nfl_state, stored):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=HTML)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: NOW))
    services.sheet.get_values_from_range.return_value = [["Last Updated", stored]]

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.sheet.clear_sheet_range.assert_not_called()
    services.sheet.write_values_to_sheet_range.assert_not_called()


def test_publish_locks_timestamp_read_and_sheet_writes_without_blocking_etr_contact(nfl_state):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=HTML)
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    services = Mock(etr_service=etr, etr_cooldown=cooldown)
    publish_lock = str(nfl_state.cooldown_path.with_suffix(".nfl-publish.lock"))

    def check_locks(*_args, **_kwargs):
        assert browser_login.acquire_lock(publish_lock) is None
        contact_lock = cooldown.contact_lock()
        assert contact_lock is not None
        contact_lock.close()

    def read_sheet(*args, **kwargs):
        check_locks(*args, **kwargs)
        return [["Last Updated", "Thu, Dec 17, 2026 07:36PM EST"]]

    services.sheet.get_values_from_range.side_effect = read_sheet
    services.sheet.clear_sheet_range.side_effect = check_locks
    services.sheet.write_values_to_sheet_range.side_effect = check_locks

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.sheet.write_values_to_sheet_range.assert_called()
    lock = browser_login.acquire_lock(publish_lock)
    assert lock is not None
    lock.close()


def test_invalid_page_consumes_only_one_window_across_runs(nfl_state):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text="<html>Unexpected page</html>")
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: NOW))
    with pytest.raises(ValueError, match="Missing DraftKings NFL Main dataset"):
        etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.etr_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: NOW)
    etr_nfl.publish_nfl_projections(services, NOW + timedelta(minutes=4), state=nfl_state)
    etr.get.assert_called_once()
    assert not services.etr_cooldown.contact_hold_active()

    with pytest.raises(ValueError, match="Missing DraftKings NFL Main dataset"):
        etr_nfl.publish_nfl_projections(services, NOW.replace(hour=12), state=nfl_state)
    assert etr.get.call_count == 2


@pytest.mark.parametrize("stage", ["authentication", "transport", "parse", "sheet read", "sheet write"])
def test_pipeline_logs_failing_nfl_stage_after_nba_writes(nfl_state, caplog, stage):
    etr = Mock(login_attempted=False, is_logged_in=stage != "authentication", terminal_failure=None)
    etr.get.return_value = Mock(text=HTML)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: NOW))
    services.sheet.get_values_from_range.return_value = []
    failure = OSError("unavailable")
    match stage:
        case "authentication":
            etr.login.side_effect = failure
        case "transport":
            etr.get.side_effect = failure
        case "parse":
            etr.get.return_value.text = "<html>Unexpected page</html>"
        case "sheet read":
            services.sheet.get_values_from_range.side_effect = failure
        case "sheet write":
            services.sheet.write_values_to_sheet_range.side_effect = failure

    factory = DepsFactory()

    def publish(*_args):
        factory.rec.record("nfl")
        etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    run_pipeline(factory.deps(write_nfl_projections=publish), force_update=True, last_updated_file="x.json")

    assert f"ETR NFL step failed: {stage}" in caplog.text
    assert factory.rec.names().index("write_etr") < factory.rec.names().index("nfl")
    assert not services.etr_cooldown.contact_hold_active()


@pytest.mark.parametrize(("month", "day", "hour"), [(6, 18, 10), (12, 15, 20), (12, 17, 18)])
def test_offseason_and_showdown_windows_make_no_requests(nfl_state, month, day, hour, caplog):
    services = Mock()
    now = NOW.replace(month=month, day=day, hour=hour)
    caplog.set_level("INFO", logger=etr_nfl.__name__)

    etr_nfl.publish_nfl_projections(services, now, state=nfl_state)

    assert [r.getMessage() for r in caplog.records] == (["ETR NFL fetch skipped: off-season"] if month == 6 else [])
    services.etr_service.get.assert_not_called()
    services.etr_service.login.assert_not_called()


def _showdown_services(nfl_state, html=SHOWDOWN_HTML, prior=None):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=html)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: SHOWDOWN_NOW))
    services.sheet.get_values_from_range.return_value = prior or []
    return services


def test_showdown_publishes_all_draftkings_slates_with_fetch_metadata(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)
    services = _showdown_services(nfl_state)

    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)

    services.etr_service.get.assert_called_once_with("https://establishtherun.com/nfl-showdown-projections/")
    body, meta = services.sheet.write_values_to_sheet_range.call_args_list
    assert body.args[0][0] == etr_nfl._SHOWDOWN_HEADERS
    assert body.args[0][1:] == [
        ["Other Slate Kicker", "K", "BUF", "BUF@MIA", "", "", "", "", "", "", "", ""],
        ["Sample Quarterback", "QB", "KC", "KC@DEN", "10000", "22.5", "2.25", "30", "40.25%", "20%", "15000", "33.75"],
        ["Zed Receiver", "WR", "DEN", "KC@DEN", "5000", "10", "2.00", "20", "0%", "3.5%", "7500", "15"],
    ]
    assert body.args[1] == "A3"
    assert body.kwargs == {"sheet_name": "ETR NFL Showdown"}
    assert meta.args[0][0][:3] == ["Fetched At (UTC)", "2026-12-18T00:02:00+00:00", "Content Hash"]
    assert [r.getMessage() for r in caplog.records] == [
        "ETR NFL Showdown fetch started",
        "ETR NFL Showdown fetched players=3 slates=2",
        "ETR NFL Showdown published to worksheet ETR NFL Showdown",
    ]


def test_showdown_unchanged_reordered_content_writes_nothing(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)
    first = _showdown_services(nfl_state)
    etr_nfl.publish_nfl_projections(first, SHOWDOWN_NOW, state=nfl_state)
    digest = first.sheet.write_values_to_sheet_range.call_args_list[-1].args[0][0][3]
    reordered = SHOWDOWN_HTML.replace('{\\"player\\":\\"Zed', '{\\"player\\":\\"Zed')
    second = _showdown_services(nfl_state, reordered, [["Fetched At (UTC)", "x", "Content Hash", digest]])

    etr_nfl.publish_nfl_projections(second, SHOWDOWN_NOW + timedelta(days=4, hours=1), state=nfl_state)

    second.sheet.clear_sheet_range.assert_not_called()
    second.sheet.write_values_to_sheet_range.assert_not_called()
    assert "ETR NFL Showdown update skipped: unchanged content hash" in caplog.text


@pytest.mark.parametrize(
    "html", ["<html>x</html>", '<script>PROJECTION_DATASET_1 = JSON.parse("{\\"rows\\":[]}")</script>']
)
def test_showdown_invalid_data_preserves_prior_rows(nfl_state, html):
    services = _showdown_services(nfl_state, html)

    with pytest.raises(ValueError, match="Showdown dataset"):
        etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)

    services.sheet.clear_sheet_range.assert_not_called()


def test_showdown_failed_write_leaves_hash_unstored(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)
    services = _showdown_services(nfl_state)
    services.sheet.write_values_to_sheet_range.side_effect = [None, OSError("boom")]

    with pytest.raises(OSError):
        etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)

    assert "published" not in caplog.text


def test_main_logs_fetch_publication_and_skip(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)
    services = _showdown_services(nfl_state, HTML)
    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    assert [r.getMessage() for r in caplog.records] == [
        "ETR NFL Main fetch started",
        "ETR NFL Main fetched players=1 slates=1",
        "ETR NFL Main published to worksheet ETR NFL Projections",
    ]


def test_main_skip_reason_is_logged(nfl_state, caplog):
    caplog.set_level("INFO", logger=etr_nfl.__name__)
    services = _showdown_services(nfl_state, HTML, [["Last Updated", "2026-12-18T00:36:57+00:00"]])
    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)
    assert "ETR NFL Main update skipped: no newer provider timestamp" in caplog.text


def test_showdown_window_edges_and_season(nfl_state):
    eastern = ZoneInfo("America/New_York")
    key = etr_nfl._window_key
    sd = etr_nfl._SHOWDOWN_WINDOWS
    assert key(datetime(2026, 12, 17, 19, 0, tzinfo=eastern), sd)
    assert key(datetime(2026, 12, 17, 19, 4, 59, tzinfo=eastern), sd)
    assert key(datetime(2026, 12, 17, 19, 5, tzinfo=eastern), sd) is None
    assert key(datetime(2026, 12, 14, 10, 0, tzinfo=eastern), sd)


def test_nfl_season_boundaries_are_inclusive():
    eastern = ZoneInfo("America/New_York")
    assert etr_nfl.is_nfl_season(datetime(2026, 9, 1, tzinfo=eastern))
    assert etr_nfl.is_nfl_season(datetime(2027, 2, 15, 23, tzinfo=eastern))
    assert not etr_nfl.is_nfl_season(datetime(2027, 2, 16, tzinfo=eastern))
    assert not etr_nfl.is_nfl_season(datetime(2026, 8, 31, 23, tzinfo=eastern))


def test_showdown_windows_follow_eastern_time_across_dst():
    eastern = ZoneInfo("America/New_York")
    sd = etr_nfl._SHOWDOWN_WINDOWS
    key = etr_nfl._window_key
    # 19:00 EDT (UTC-4) and 19:00 EST (UTC-5) are both windows
    assert key(datetime(2026, 9, 10, 23, 1, tzinfo=UTC).astimezone(eastern), sd)
    assert key(datetime(2026, 12, 18, 0, 1, tzinfo=UTC).astimezone(eastern), sd)


def test_showdown_window_claimed_once(nfl_state):
    services = _showdown_services(nfl_state)
    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)
    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW + timedelta(minutes=1), state=nfl_state)
    services.etr_service.get.assert_called_once()
