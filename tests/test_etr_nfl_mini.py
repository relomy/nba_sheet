"""The Early Only, Afternoon Only and Saturday slates: fetch windows, parsing and the saved file (invented players)."""

import json
from contextlib import suppress
from datetime import datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet import config
from nba_sheet.services import etr_nfl, etr_nfl_windows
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


def claim_main_and_showdown(nfl_state, at):
    """The Main or Showdown window already open was attempted when it started; it comes before Mini's."""
    opened = etr_nfl_windows._scheduled_source(at)
    if opened:
        nfl_state.claim_window(opened[1], opened[0])


def fetch(nfl_state, html, at=SATURDAY):
    claim_main_and_showdown(nfl_state, at)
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


@pytest.mark.parametrize("decoded", ["[]", "null", '{"rows": 3}'], ids=["a list", "null", "rows is a number"])
def test_a_malformed_dataset_skips_only_its_own_list(nfl_state, caplog, decoded):
    broken = mini_list(f"{PREFIX}Afternoon Slate", [], dataset_id=14).replace(
        json.dumps(json.dumps({"rows": []})), json.dumps(decoded)
    )
    caplog.set_level("WARNING", logger="nba_sheet.services.etr_nfl_mini")

    fetch(nfl_state, broken + PAGE)

    assert {p["slate"] for p in saved()["players"]} == {"Early Slate", "Saturday"}
    assert "ETR NFL Mini list skipped: slate='Afternoon Slate'" in caplog.text


def test_a_list_that_shares_a_data_id_with_a_skipped_list_keeps_its_own_rows(nfl_state):
    other = mini_list("FanDuel NFL DFS Projections - Early Slate", [mini_row("Fan", "AAA", "BBB")], dataset_id=5)
    unnamed = mini_list("DraftKings Other", [mini_row("Odd", "AAA", "BBB")], dataset_id=5)
    mine = mini_list(f"{PREFIX}Early Slate", EARLY, dataset_id=5)

    fetch(nfl_state, other + unnamed + mine)

    assert [(p["slate"], p["player"]) for p in saved()["players"]] == [
        ("Early Slate", "Ann Early"),
        ("Early Slate", "Bob Early"),
    ]


def test_a_page_of_message_rows_ends_quietly_as_not_published_and_keeps_the_last_saved_data(nfl_state, caplog):
    fetch(nfl_state, PAGE)
    before = MINI_PATH().read_bytes()
    caplog.set_level("INFO", logger="nba_sheet.services.etr_nfl_page")

    fetch(nfl_state, mini_list(f"{PREFIX}Saturday", [{"message": "x"}], dataset_id=1), at=SATURDAY + timedelta(days=1))

    assert "ETR NFL Mini projections are not published yet" in caplog.text
    assert MINI_PATH().read_bytes() == before


def test_a_page_with_no_list_at_all_raises_and_keeps_the_last_saved_data(nfl_state):
    fetch(nfl_state, PAGE)
    before = MINI_PATH().read_bytes()

    with pytest.raises(ValueError, match="Missing DraftKings NFL Mini datasets") as raised:
        fetch(nfl_state, "<html>x</html>", at=SATURDAY + timedelta(days=1))

    assert raised.value.__notes__ == ["ETR NFL step failed: parse"]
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
    if url == etr_nfl.MINI_URL:
        claim_main_and_showdown(nfl_state, at)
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


def test_a_failed_mini_save_raises_and_keeps_the_last_saved_file(nfl_state):
    fetch(nfl_state, PAGE)
    before = MINI_PATH().read_bytes()
    failing = etr_nfl.NflState(
        nfl_state.cooldown_path, nfl_state.browser_lock_path, write_saved=Mock(side_effect=OSError)
    )

    at = SATURDAY + timedelta(days=1)
    claim_main_and_showdown(nfl_state, at)
    with pytest.raises(OSError) as raised:
        etr_nfl.publish_nfl_projections(services_for(nfl_state, PAGE, at), at, state=failing)

    assert "ETR NFL step failed: save" in raised.value.__notes__
    assert MINI_PATH().read_bytes() == before


@pytest.mark.parametrize(
    ("day", "hour", "minute", "main_window"),
    [
        (26, 15, 40, "2026-12-26T15:00:00-05:00"),  # Saturday: Main's 3:00 PM window ran to Showdown's 5:00 PM
        (27, 12, 30, "2026-12-27T12:00:00-05:00"),  # Sunday: to Main's 12:45 PM
        (27, 15, 30, "2026-12-27T12:45:00-05:00"),  # Sunday: to Main's 3:45 PM
    ],
)
def test_a_mini_start_does_not_close_the_main_window_that_was_open(day, hour, minute, main_window):
    at = datetime(2026, 12, day, hour, minute, tzinfo=EASTERN)

    assert etr_nfl_windows._scheduled_source(at) == ("Main", main_window)
    assert [source for source, _ in etr_nfl_windows.open_windows(at)] == ["Main", "Mini"]


def test_open_windows_are_ordered_by_start_not_by_source_name(monkeypatch):
    monkeypatch.setattr(etr_nfl_windows, "_MAIN_WINDOWS", ((),) * 7)

    assert [source for source, _ in etr_nfl_windows.open_windows(SATURDAY)] == ["Showdown", "Mini"]


def test_an_unknown_source_raises_before_the_page_is_requested():
    services, etr = Mock(), Mock()

    with pytest.raises(KeyError):
        etr_nfl._request_page(services, etr, "Other")

    etr.get.assert_not_called()


def test_a_mini_window_closes_when_the_next_window_of_any_source_starts():
    before = datetime(2026, 12, 27, 12, 44, tzinfo=EASTERN)
    after = datetime(2026, 12, 27, 12, 45, tzinfo=EASTERN)

    assert ("Mini", "2026-12-27T12:20:00-05:00") in etr_nfl_windows.open_windows(before)
    assert [source for source, _ in etr_nfl_windows.open_windows(after)] == ["Main"]


def test_a_main_window_held_past_a_mini_start_is_still_fetched_and_mini_follows(nfl_state):
    at = SATURDAY + timedelta(minutes=10)  # Main's 3:00 PM window was held; Mini's 3:30 PM window has opened
    services = services_for(nfl_state, HTML, at)
    services.sheet.get_values_from_range.return_value = []

    etr_nfl.publish_nfl_projections(services, at, state=nfl_state)
    services.etr_service.get.return_value = Mock(text=PAGE)
    etr_nfl.publish_nfl_projections(services, at + timedelta(minutes=5), state=nfl_state)
    etr_nfl.publish_nfl_projections(services, at + timedelta(minutes=10), state=nfl_state)

    assert [call.args[0] for call in services.etr_service.get.call_args_list] == [etr_nfl._MAIN_URL, etr_nfl.MINI_URL]
