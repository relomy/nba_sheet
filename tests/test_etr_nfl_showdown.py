from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.pipeline import run_pipeline
from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.implementations.etr_service import EtrService
from tests.etr_nfl_helpers import HTML, NOW, SHOWDOWN_HTML, SHOWDOWN_NOW, showdown_html, showdown_rows
from tests.pipeline_helpers import DepsFactory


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

    services.etr_service.get.assert_called_once_with(
        "https://establishtherun.com/draftkings-showdown-and-fanduel-single-game-projections/"
    )
    body, meta = services.sheet.write_values_to_sheet_range.call_args_list
    assert body.args[0][0] == etr_nfl._SHOWDOWN_HEADERS
    assert body.args[0][1:] == [
        ["Other Slate Kicker", "K", "BUF", "BUF@MIA", "", "", "", "", "", "", "", ""],
        ["Sample Quarterback", "QB", "KC", "KC@DEN", "10000", "22.5", "2.25", "30", "40.25%", "20%", "15000", "33.75"],
        ["Zed Receiver", "WR", "DEN", "KC@DEN", "5000", "10", "2.00", "20", "0%", "3.5%", "7500", "15"],
    ]
    assert body.args[1] == "A3"
    assert body.kwargs == {"sheet_name": "ETR NFL Showdown"}
    assert meta.args[0][0][:3] == ["Fetched At (UTC)", "2026-12-18T00:32:00+00:00", "Content Hash"]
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
    original = showdown_rows()
    reordered = showdown_html(list(reversed(original)))
    assert reordered != showdown_html(original)
    second = _showdown_services(nfl_state, reordered, [["Fetched At (UTC)", "x", "Content Hash", digest]])

    etr_nfl.publish_nfl_projections(second, SHOWDOWN_NOW + timedelta(days=4), state=nfl_state)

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
    assert key(datetime(2026, 12, 17, 19, 30, tzinfo=eastern), sd)
    assert key(datetime(2026, 12, 17, 19, 34, 59, tzinfo=eastern), sd)
    assert key(datetime(2026, 12, 17, 19, 35, tzinfo=eastern), sd) is None


@pytest.mark.parametrize(
    ("day", "hours"),
    [  # a week of December 2026, Monday 21st to Sunday 27th
        *[(day, ["11:00", "14:00", "17:00", "19:30"]) for day in range(21, 27)],
        (27, ["17:00", "19:30"]),
    ],
)
def test_showdown_windows_for_each_day_of_the_week(day, hours):
    start = datetime(2026, 12, day, tzinfo=ZoneInfo("America/New_York"))
    minutes = [start + timedelta(minutes=minute) for minute in range(0, 24 * 60, 5)]
    assert [f"{m:%H:%M}" for m in minutes if etr_nfl._window_key(m, etr_nfl._SHOWDOWN_WINDOWS)] == hours


@pytest.mark.parametrize("day", range(21, 28))
def test_no_showdown_window_is_hidden_by_a_main_window(day):
    date = datetime(2026, 12, day, tzinfo=ZoneInfo("America/New_York"))
    for scheduled in etr_nfl._SHOWDOWN_WINDOWS[date.weekday()]:
        source = etr_nfl._scheduled_source(date.replace(hour=scheduled.hour, minute=scheduled.minute))
        assert source is not None
        assert source[0] == "Showdown"


def _at(hour, minute=0, day=25):
    return datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo("America/New_York"))


def _run_at(nfl_state, when, html=SHOWDOWN_HTML, prior=None):
    services = _showdown_services(nfl_state, html, prior)
    services.etr_cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: when)
    etr_nfl.publish_nfl_projections(services, when, state=nfl_state)
    return services


def _stored_hash(services):
    return [["Fetched At (UTC)", "x", "Content Hash", services.sheet.write_values_to_sheet_range.call_args[0][0][0][3]]]


def test_after_a_new_slate_is_saved_only_the_late_refresh_contacts_etr(nfl_state):
    _run_at(nfl_state, _at(11)).etr_service.get.assert_called_once()
    _run_at(nfl_state, _at(14)).etr_service.get.assert_not_called()
    _run_at(nfl_state, _at(17)).etr_service.get.assert_not_called()
    _run_at(nfl_state, _at(19, 30)).etr_service.get.assert_called_once()
    _run_at(nfl_state, _at(11, day=26)).etr_service.get.assert_called_once()


def test_changed_numbers_for_the_saved_slates_do_not_stop_the_retries(nfl_state):
    first = _run_at(nfl_state, _at(19, 30, day=24))
    rows = showdown_rows()
    rows[0]["projection"] = 11

    _run_at(nfl_state, _at(11), showdown_html(rows), _stored_hash(first))

    _run_at(nfl_state, _at(14)).etr_service.get.assert_called_once()


def test_a_page_not_posted_yet_is_retried_without_any_cooldown(nfl_state):
    message = showdown_html([{"message": "Projections are not available yet"}])
    for hour in (11, 14, 17):
        services = _run_at(nfl_state, _at(hour), message)
        services.etr_service.get.assert_called_once()
        services.sheet.write_values_to_sheet_range.assert_not_called()
    assert not services.etr_cooldown.contact_hold_active()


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
    # 19:30 EDT (UTC-4) and 19:30 EST (UTC-5) are both windows
    assert key(datetime(2026, 9, 10, 23, 31, tzinfo=UTC).astimezone(eastern), sd)
    assert key(datetime(2026, 12, 18, 0, 31, tzinfo=UTC).astimezone(eastern), sd)


def test_showdown_window_claimed_once(nfl_state):
    services = _showdown_services(nfl_state)
    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)
    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW + timedelta(minutes=1), state=nfl_state)
    services.etr_service.get.assert_called_once()


def test_showdown_changed_content_replaces_rows_and_changes_hash(nfl_state):
    first = _showdown_services(nfl_state)
    etr_nfl.publish_nfl_projections(first, SHOWDOWN_NOW, state=nfl_state)
    digest = first.sheet.write_values_to_sheet_range.call_args_list[-1].args[0][0][3]
    rows = showdown_rows()
    rows[0]["projection"] = 11
    second = _showdown_services(nfl_state, showdown_html(rows), [["Fetched At (UTC)", "x", "Content Hash", digest]])

    etr_nfl.publish_nfl_projections(second, SHOWDOWN_NOW + timedelta(days=4), state=nfl_state)

    body, meta = second.sheet.write_values_to_sheet_range.call_args_list
    assert body.args[0][3][5] == "11"
    assert meta.args[0][0][3] != digest


def test_showdown_failed_publication_is_republished_in_a_later_window(nfl_state):
    failing = _showdown_services(nfl_state)
    failing.sheet.write_values_to_sheet_range.side_effect = [None, OSError("boom")]
    with pytest.raises(OSError):
        etr_nfl.publish_nfl_projections(failing, SHOWDOWN_NOW, state=nfl_state)

    later = _showdown_services(nfl_state)  # the sheet never stored a hash
    etr_nfl.publish_nfl_projections(later, SHOWDOWN_NOW + timedelta(days=1), state=nfl_state)

    assert later.sheet.write_values_to_sheet_range.call_count == 2


def test_showdown_ignores_non_draftkings_rows_and_keeps_zero_values(nfl_state):
    services = _showdown_services(nfl_state)
    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)

    published = services.sheet.write_values_to_sheet_range.call_args_list[0].args[0]
    assert "Fan Duel Guy" not in {row[0] for row in published}
    assert ["Zed Receiver", "WR", "DEN", "KC@DEN"] == published[3][:4]
    assert published[3][8] == "0%"


@pytest.mark.parametrize(
    ("status", "body", "category"),
    [(429, "", "rate_limited"), (200, "Unusually high activity on this account", "account_blocked")],
)
def test_showdown_terminal_response_starts_shared_cooldown(nfl_state, status, body, category):
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: SHOWDOWN_NOW)
    service = EtrService("user", "password", now=lambda: SHOWDOWN_NOW)
    service.is_logged_in = True
    service.session = Mock()
    service.session.get.return_value = Mock(status_code=status, text=body, headers={})
    services = Mock(etr_service=service, etr_cooldown=cooldown)

    etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)

    service.session.get.assert_called_once()
    assert (
        service.session.get.call_args.args[0]
        == "https://establishtherun.com/draftkings-showdown-and-fanduel-single-game-projections/"
    )
    services.sheet.write_values_to_sheet_range.assert_not_called()
    assert cooldown.peek().category == category


def test_main_wins_when_both_sources_are_eligible(nfl_state, monkeypatch):
    saturday_main = NOW.replace(day=19, hour=10, minute=1)
    monkeypatch.setattr(etr_nfl, "_SHOWDOWN_WINDOWS", ((),) * 5 + ((etr_nfl.time(10),), ()))
    services = _showdown_services(nfl_state, HTML)

    etr_nfl.publish_nfl_projections(services, saturday_main, state=nfl_state)

    services.etr_service.get.assert_called_once_with(
        "https://establishtherun.com/draftkings-fanduel-yahoo-projections/"
    )


@pytest.mark.parametrize("stage", ["transport", "parse", "sheet read", "sheet write"])
def test_pipeline_logs_failing_showdown_stage_without_touching_nba_or_cooldown(nfl_state, caplog, stage):
    services = _showdown_services(nfl_state)
    failure = OSError("unavailable")
    match stage:
        case "transport":
            services.etr_service.get.side_effect = failure
        case "parse":
            services.etr_service.get.return_value.text = "<html>Unexpected page</html>"
        case "sheet read":
            services.sheet.get_values_from_range.side_effect = failure
        case "sheet write":
            services.sheet.write_values_to_sheet_range.side_effect = failure
    factory = DepsFactory()

    def publish(*_args):
        factory.rec.record("nfl")
        etr_nfl.publish_nfl_projections(services, SHOWDOWN_NOW, state=nfl_state)

    run_pipeline(factory.deps(write_nfl_projections=publish), force_update=True, last_updated_file="x.json")

    assert f"ETR NFL step failed: {stage}" in caplog.text
    assert factory.rec.names().index("write_etr") < factory.rec.names().index("nfl")
    assert not services.etr_cooldown.contact_hold_active()
    services.etr_service.get.assert_called_once()
