"""The dashboard's NFL files carry each game's kickoff as UTC, when the schedule has it."""

import json
import logging
from datetime import UTC, datetime

import pytest

from nba_sheet.services.nfl_dashboard import build_nfl_file
from nba_sheet.services.nfl_saved import NflSaved
from nba_sheet.services.nfl_schedule import parse_schedule
from tests.nfl_schedule_helpers import schedule_csv

SCHEDULE = parse_schedule(schedule_csv())
SEA_KICKOFF = "2026-12-27T21:25:00+00:00"


def build(
    source: str, players: list[dict], schedule=SCHEDULE, time=datetime(2026, 12, 26, 12, tzinfo=UTC)
) -> list[dict]:
    return json.loads(build_nfl_file(NflSaved(source, time, players), schedule))["players"]


def main_row(team: str, opponent: str) -> dict:
    return {"player": f"{team} Guy", "position": "WR", "team": team, "opponent": opponent}


def test_main_rows_get_the_kickoff_of_their_game() -> None:
    rows = build(
        "Main", [main_row("LAR", "@SEA"), main_row("SEA", "LAR"), main_row("NE", "JAC"), main_row("LAR", "KC")]
    )
    assert [row.get("kickoff") for row in rows] == [SEA_KICKOFF, SEA_KICKOFF, "2026-12-27T18:00:00+00:00", None]


def test_the_ET_date_of_the_files_time_sets_where_the_search_starts() -> None:
    late_night_utc = datetime(2026, 12, 28, 3, 0, tzinfo=UTC)  # still Dec 27 in ET
    assert build("Main", [main_row("LAR", "SEA")], time=late_night_utc)[0]["kickoff"] == SEA_KICKOFF
    assert "kickoff" not in build("Main", [main_row("LAR", "SEA")], time=datetime(2026, 12, 28, 6, tzinfo=UTC))[0]


def test_a_two_team_showdown_slate_gets_a_kickoff() -> None:
    rows = build(
        "Showdown",
        [{"player": "A", "team": "LAR", "slate": "LAR@SEA"}, {"player": "B", "team": "SEA", "slate": "LAR@SEA"}],
    )
    assert [row["kickoff"] for row in rows] == [SEA_KICKOFF, SEA_KICKOFF]


def test_other_showdown_slates_get_none() -> None:
    rows = build(
        "Showdown",
        [
            {"player": "A", "team": "LAR", "slate": "all"},
            {"player": "B", "team": "SEA", "slate": "all"},
            {"player": "C", "team": "NE", "slate": "all"},
            {"player": "D", "team": "KC", "slate": "solo"},
            {"player": "E", "team": "KC"},
        ],
    )
    assert all("kickoff" not in row for row in rows)


def test_no_schedule_means_no_kickoffs() -> None:
    assert "kickoff" not in build("Main", [main_row("LAR", "SEA")], schedule=None)[0]


def test_an_unknown_team_code_is_logged_once(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        rows = build("Main", [main_row("XYZ", "SEA"), main_row("XYZ", "LAR")])
    assert all("kickoff" not in row for row in rows)
    assert caplog.text.count("NFL_SCHEDULE_UNKNOWN_TEAM team=XYZ") == 1


def test_unset_week_18_times_give_none() -> None:
    rows = build("Main", [main_row("LAR", "SEA")], time=datetime(2027, 1, 2, 12, tzinfo=UTC))
    assert "kickoff" not in rows[0]
