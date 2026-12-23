"""The NFL publisher saves each source's full parsed rows next to its worksheet write (made-up players only)."""

import json
import logging
from dataclasses import replace
from datetime import UTC, timedelta
from unittest.mock import Mock

import pytest

from nba_sheet import config
from nba_sheet.services import etr_nfl, nfl_saved
from nba_sheet.services.etr_cooldown import EtrCooldown
from tests.etr_nfl_helpers import HTML, NOW, SHOWDOWN_HTML, SHOWDOWN_NOW

MAIN_PATH = lambda: config.nfl_saved_path("Main")  # noqa: E731
SHOWDOWN_PATH = lambda: config.nfl_saved_path("Showdown")  # noqa: E731


def services_for(nfl_state, html, at, prior=None):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=html)
    services = Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: at))
    services.sheet.get_values_from_range.return_value = prior or []
    return services


def saved(path):
    return json.loads(path.read_text())


def test_main_fetch_saves_every_field_etr_sent_with_its_update_time(nfl_state):
    etr_nfl.publish_nfl_projections(services_for(nfl_state, HTML, NOW), NOW, state=nfl_state)

    assert saved(MAIN_PATH()) == {
        "version": 1,
        "source": "Main",
        "time": "2026-12-18T00:36:57+00:00",
        "players": [
            {
                "player": "Sample Quarterback",
                "team": "KC",
                "opponent": "DEN",
                "position": "QB",
                "salary": 8800,
                "projection": 22.5,
                "value": 99,
                "floor": 12,
                "ceiling": 30,
                "smallOwnership": 14.4,
                "largeOwnership": 15.2,
                "playerId": 1,
            }
        ],
    }
    assert not SHOWDOWN_PATH().exists()


def test_showdown_fetch_saves_draftkings_players_in_worksheet_order_with_fetch_time(nfl_state):
    etr_nfl.publish_nfl_projections(services_for(nfl_state, SHOWDOWN_HTML, SHOWDOWN_NOW), SHOWDOWN_NOW, state=nfl_state)

    data = saved(SHOWDOWN_PATH())
    assert data["time"] == "2026-12-18T00:02:00+00:00"
    assert [p["player"] for p in data["players"]] == ["Other Slate Kicker", "Sample Quarterback", "Zed Receiver"]
    assert data["players"][2]["site"] == "DK"
    assert not MAIN_PATH().exists()


def test_main_with_nothing_newer_keeps_the_saved_file_and_its_time(nfl_state):
    etr_nfl.publish_nfl_projections(services_for(nfl_state, HTML, NOW), NOW, state=nfl_state)
    before = MAIN_PATH().read_bytes()
    prior = [["Last Updated", "2026-12-18T00:36:57+00:00"]]
    later = NOW + timedelta(days=7)
    newer_clock = services_for(nfl_state, HTML, later, prior)

    etr_nfl.publish_nfl_projections(newer_clock, later, state=nfl_state)

    newer_clock.sheet.write_values_to_sheet_range.assert_not_called()
    assert MAIN_PATH().read_bytes() == before


def test_main_with_nothing_newer_still_writes_a_missing_file(nfl_state):
    prior = [["Last Updated", "2026-12-18T00:36:57+00:00"]]
    services = services_for(nfl_state, HTML, NOW, prior)

    etr_nfl.publish_nfl_projections(services, NOW, state=nfl_state)

    services.sheet.write_values_to_sheet_range.assert_not_called()
    assert saved(MAIN_PATH())["time"] == "2026-12-18T00:36:57+00:00"


def test_showdown_unchanged_content_keeps_the_file_and_writes_a_missing_one(nfl_state):
    first = services_for(nfl_state, SHOWDOWN_HTML, SHOWDOWN_NOW)
    etr_nfl.publish_nfl_projections(first, SHOWDOWN_NOW, state=nfl_state)
    digest = first.sheet.write_values_to_sheet_range.call_args_list[-1].args[0][0][3]
    prior = [["Fetched At (UTC)", "x", "Content Hash", digest]]
    later = SHOWDOWN_NOW + timedelta(days=4, hours=1)
    before = SHOWDOWN_PATH().read_bytes()

    etr_nfl.publish_nfl_projections(services_for(nfl_state, SHOWDOWN_HTML, later, prior), later, state=nfl_state)
    assert SHOWDOWN_PATH().read_bytes() == before

    SHOWDOWN_PATH().unlink()
    latest = later + timedelta(days=7)
    etr_nfl.publish_nfl_projections(services_for(nfl_state, SHOWDOWN_HTML, latest, prior), latest, state=nfl_state)
    assert saved(SHOWDOWN_PATH())["time"] == latest.astimezone(UTC).isoformat()


@pytest.mark.parametrize(
    "html", ["<html>x</html>", '<script>PROJECTION_DATASET_1 = JSON.parse("{\\"rows\\":[]}")</script>']
)
def test_invalid_showdown_dataset_leaves_the_last_good_file(nfl_state, html):
    etr_nfl.publish_nfl_projections(services_for(nfl_state, SHOWDOWN_HTML, SHOWDOWN_NOW), SHOWDOWN_NOW, state=nfl_state)
    before = SHOWDOWN_PATH().read_bytes()
    later = SHOWDOWN_NOW + timedelta(days=4, hours=1)

    with pytest.raises(ValueError, match="Showdown dataset"):
        etr_nfl.publish_nfl_projections(services_for(nfl_state, html, later), later, state=nfl_state)

    assert SHOWDOWN_PATH().read_bytes() == before


def test_failed_save_is_logged_and_the_worksheet_write_still_happens(nfl_state, caplog):
    def broken(path, text):
        raise OSError("disk full")

    services = services_for(nfl_state, HTML, NOW)

    etr_nfl.publish_nfl_projections(services, NOW, state=replace(nfl_state, write_saved=broken))

    assert services.sheet.write_values_to_sheet_range.call_count == 2
    assert f"NFL_SAVE_FAILED source=Main path={MAIN_PATH()}" in caplog.messages
    assert caplog.records[-1].levelno == logging.ERROR


def test_a_failed_save_is_retried_by_the_next_fetch_even_when_nothing_is_newer(nfl_state):
    def broken(path, text):
        raise OSError("disk full")

    etr_nfl.publish_nfl_projections(services_for(nfl_state, HTML, NOW), NOW, state=nfl_state)
    newer_html = HTML.replace("2026-12-18T00:36:57", "2026-12-19T00:36:57")
    first_prior = [["Last Updated", "2026-12-18T00:36:57+00:00"]]
    second, third = NOW + timedelta(days=7), NOW + timedelta(days=14)

    failing = replace(nfl_state, write_saved=broken)
    etr_nfl.publish_nfl_projections(services_for(nfl_state, newer_html, second, first_prior), second, state=failing)
    second_prior = [["Last Updated", "2026-12-19T00:36:57+00:00"]]
    after = services_for(nfl_state, newer_html, third, second_prior)
    etr_nfl.publish_nfl_projections(after, third, state=nfl_state)

    after.sheet.write_values_to_sheet_range.assert_not_called()
    assert saved(MAIN_PATH())["time"] == "2026-12-19T00:36:57+00:00"


def test_loading_rejects_the_wrong_source_a_newer_version_and_empty_players(tmp_path):
    path = tmp_path / "saved.json"
    good = {"version": 1, "source": "Main", "time": "2026-12-18T00:36:57+00:00", "players": [{"player": "A"}]}
    for change in ({"source": "Showdown"}, {"version": 2}, {"players": []}, {"time": "2026-12-18T00:36:57"}):
        path.write_text(json.dumps({**good, **change}))
        with pytest.raises(nfl_saved.NflSavedError):
            nfl_saved.load_nfl_rows(path, "Main")
    path.write_text(json.dumps(good))
    assert nfl_saved.load_nfl_rows(path, "Main").players == [{"player": "A"}]
