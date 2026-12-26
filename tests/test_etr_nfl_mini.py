"""The Early Only, Afternoon Only and Saturday slates: fetch windows, parsing and the saved file (invented players)."""

import json
import logging
from contextlib import suppress
from datetime import datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet import config
from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown
from tests.etr_nfl_helpers import HTML, SHOWDOWN_HTML, mini_list, mini_row

EASTERN = ZoneInfo("America/New_York")
PREFIX = "DraftKings NFL DFS Projections - "
SATURDAY = datetime(2026, 12, 26, 15, 30, tzinfo=EASTERN)
EARLY = [mini_row("Ann Early", "AAA", "BBB"), mini_row("Bob Early", "BBB", "@AAA")]
SAT = [mini_row("Cy Sat", "CCC", "DDD"), mini_row("Di Sat", "DDD", "CCC"), mini_row("Stray Row", "NE", "ZZZ")]
PAGE = mini_list(f"{PREFIX}Early Slate", EARLY, dataset_id=11) + mini_list(f"{PREFIX}Saturday", SAT, dataset_id=12)
MINI_PATH = lambda: config.nfl_saved_path("Mini")  # noqa: E731


def services_for(nfl_state, html, at):
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(text=html)
    return Mock(etr_service=etr, etr_cooldown=EtrCooldown(nfl_state.cooldown_path, lambda: at))


def fetch(nfl_state, html, at=SATURDAY):
    services = services_for(nfl_state, html, at)
    etr_nfl.publish_nfl_projections(services, at, state=nfl_state)
    return services


def saved():
    return json.loads(MINI_PATH().read_text())


def test_two_lists_on_one_page_are_saved_named_from_their_titles_without_the_stray_row(nfl_state):
    services = fetch(nfl_state, PAGE)

    services.etr_service.get.assert_called_once_with(etr_nfl.MINI_URL)
    services.sheet.write_values_to_sheet_range.assert_not_called()
    data = saved()
    assert (data["source"], data["time"]) == ("Mini", "2026-12-26T18:48:05+00:00")
    assert [(p["slate"], p["player"], p["updatedAt"]) for p in data["players"]] == [
        ("Early Slate", "Ann Early", "2026-12-26T18:48:05+00:00"),
        ("Early Slate", "Bob Early", "2026-12-26T18:48:05+00:00"),
        ("Saturday", "Cy Sat", "2026-12-26T18:48:05+00:00"),
        ("Saturday", "Di Sat", "2026-12-26T18:48:05+00:00"),
    ]
    assert data["players"][0]["ownership"] == 7.5


def test_a_title_not_seen_before_names_its_slate_and_each_list_keeps_its_own_time(nfl_state):
    page = mini_list(f"{PREFIX}Afternoon Slate", EARLY, dataset_id=5, updated="2026-12-27T17:00:00+00:00") + mini_list(
        f"{PREFIX}Saturday", SAT[:2], dataset_id=5, updated="2026-12-19T18:00:00+00:00"
    )

    fetch(nfl_state, page, at=SATURDAY + timedelta(days=1))

    data = saved()
    assert {(p["slate"], p["updatedAt"]) for p in data["players"]} == {
        ("Afternoon Slate", "2026-12-27T17:00:00+00:00"),
        ("Saturday", "2026-12-19T18:00:00+00:00"),
    }
    assert data["time"] == "2026-12-27T17:00:00+00:00"


def test_only_draftkings_lists_are_taken(nfl_state):
    page = PAGE + mini_list("FanDuel NFL DFS Projections - Early Slate", [mini_row("Fan", "AAA", "BBB")], dataset_id=13)

    fetch(nfl_state, page)

    assert {p["player"] for p in saved()["players"]} == {"Ann Early", "Bob Early", "Cy Sat", "Di Sat"}


def test_one_unreadable_list_does_not_stop_the_others(nfl_state, caplog):
    broken = mini_list(f"{PREFIX}Afternoon Slate", [{"message": "not yet"}], dataset_id=14)
    caplog.set_level("WARNING", logger="nba_sheet.services.etr_nfl_mini")

    fetch(nfl_state, broken + PAGE)

    assert {p["slate"] for p in saved()["players"]} == {"Early Slate", "Saturday"}
    assert "ETR NFL Mini list skipped: slate='Afternoon Slate'" in caplog.text


@pytest.mark.parametrize("html", [mini_list(f"{PREFIX}Saturday", [{"message": "x"}], dataset_id=1), "<html>x</html>"])
def test_no_readable_list_keeps_the_last_saved_data(nfl_state, html):
    fetch(nfl_state, PAGE)
    before = MINI_PATH().read_bytes()

    try:
        fetch(nfl_state, html, at=SATURDAY + timedelta(days=1))
    except ValueError as error:
        assert "Mini" in str(error)

    assert MINI_PATH().read_bytes() == before


@pytest.mark.parametrize(
    ("day", "hour", "minute", "url"),
    [
        (26, 15, 30, etr_nfl.MINI_URL),  # Saturday
        (27, 12, 20, etr_nfl.MINI_URL),  # Sunday
        (27, 15, 25, etr_nfl.MINI_URL),
        (27, 12, 19, etr_nfl._MAIN_URL),  # a minute earlier is still the 9:00 Main window
        (28, 12, 20, etr_nfl._SHOWDOWN_URL),  # Monday: only Showdown's own windows
        (25, 15, 30, etr_nfl._SHOWDOWN_URL),  # Friday
    ],
)
def test_each_new_fetch_time_makes_one_request_and_other_days_none(nfl_state, day, hour, minute, url):
    at = datetime(2026, 12, day, hour, minute, tzinfo=EASTERN)
    services = services_for(nfl_state, PAGE, at)

    with suppress(ValueError):  # the page is Mini's, so another source's parse fails after its one request
        etr_nfl.publish_nfl_projections(services, at, state=nfl_state)

    assert [call.args[0] for call in services.etr_service.get.call_args_list] == [url]


def test_a_mini_fetch_claims_its_window_so_it_is_never_retried(nfl_state):
    services = fetch(nfl_state, PAGE)

    etr_nfl.publish_nfl_projections(services, SATURDAY + timedelta(minutes=5), state=nfl_state)

    assert services.etr_service.get.call_count == 1


def test_main_and_showdown_fetches_do_not_touch_the_mini_file(nfl_state):
    fetch(nfl_state, PAGE)
    before = MINI_PATH().read_bytes()

    fetch(nfl_state, HTML, at=datetime(2026, 12, 19, 10, tzinfo=EASTERN))
    fetch(nfl_state, SHOWDOWN_HTML, at=datetime(2026, 12, 17, 19, 32, tzinfo=EASTERN))

    assert MINI_PATH().read_bytes() == before


def test_a_failed_mini_save_is_logged_and_removes_the_stale_file(nfl_state, caplog):
    fetch(nfl_state, PAGE)
    failing = etr_nfl.NflState(
        nfl_state.cooldown_path, nfl_state.browser_lock_path, write_saved=Mock(side_effect=OSError)
    )
    caplog.set_level(logging.ERROR)

    at = SATURDAY + timedelta(days=1)
    etr_nfl.publish_nfl_projections(services_for(nfl_state, PAGE, at), at, state=failing)

    assert "NFL_SAVE_FAILED source=Mini" in caplog.text
    assert not MINI_PATH().exists()
