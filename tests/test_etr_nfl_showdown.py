from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown

NOW = datetime(2026, 12, 19, 10, tzinfo=ZoneInfo("America/New_York"))
HTML = (Path(__file__).parent / "fixtures" / "etr_nfl_main.html").read_text(encoding="utf-8")
SHOWDOWN_HTML = (Path(__file__).parent / "fixtures" / "etr_nfl_showdown.html").read_text(encoding="utf-8")
SHOWDOWN_NOW = datetime(2026, 12, 17, 19, 2, tzinfo=ZoneInfo("America/New_York"))


@pytest.fixture
def nfl_state(tmp_path):
    return etr_nfl.NflState(tmp_path / "etr.json", str(tmp_path / "etr.lock"))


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
