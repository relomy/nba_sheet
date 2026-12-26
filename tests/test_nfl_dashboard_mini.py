"""The Mini dashboard file: slates by name, one ownership number, and kickoffs searched from each list's own time."""

import json
from datetime import UTC, datetime

import pytest

from nba_sheet import config
from nba_sheet.cli import snapshot_upload
from nba_sheet.services.nfl_dashboard import build_nfl_file
from nba_sheet.services.nfl_saved import NflSaved, save_nfl_rows
from nba_sheet.services.nfl_schedule import parse_schedule
from tests.nfl_schedule_helpers import schedule_csv
from tests.snapshot_upload_helpers import FakeClient

SCHEDULE = parse_schedule(schedule_csv())
FETCHED = datetime(2026, 12, 27, 12, tzinfo=UTC)
THIS_WEEK = "2026-12-26T18:48:05+00:00"
LAST_WEEK = "2026-12-18T18:48:05+00:00"


def mini(slate: str, team: str, opponent: str, updated: str = THIS_WEEK) -> dict:
    return {
        "player": f"{team} Guy",
        "position": "WR",
        "team": team,
        "opponent": opponent,
        "slate": slate,
        "salary": 5000,
        "projection": 10,
        "ceiling": 20,
        "ownership": 7.5,
        "floor": 3,
        "updatedAt": updated,
    }


def build(players: list[dict], schedule=SCHEDULE) -> dict:
    return json.loads(build_nfl_file(NflSaved("Mini", FETCHED, players), schedule))


def test_rows_carry_slate_one_own_and_their_lists_time_but_no_floor():
    (row,) = build([mini("Early Slate", "SEA", "LAR")])["players"]

    assert row == {
        "player": "SEA Guy",
        "position": "WR",
        "team": "SEA",
        "opponent": "LAR",
        "slate": "Early Slate",
        "salary": 5000,
        "projection": 10,
        "ceiling": 20,
        "own": 7.5,
        "points_per_1k": 2.0,
        "updated_at": THIS_WEEK,
        "kickoff": "2026-12-27T21:25:00+00:00",
    }
    assert build([mini("Early Slate", "SEA", "LAR")])["time_kind"] == "etr_updated_at"


def test_an_old_list_gets_its_own_past_kickoff_not_next_weeks():
    players = [mini("Saturday", "SEA", "LAR", LAST_WEEK), mini("Early Slate", "NE", "JAC", THIS_WEEK)]

    rows = build(players)["players"]

    assert [row.get("kickoff") for row in rows] == [None, "2026-12-27T18:00:00+00:00"]


def test_unknown_games_have_no_kickoff():
    (row,) = build([mini("Early Slate", "AAA", "BBB")])["players"]

    assert "kickoff" not in row


@pytest.mark.usefixtures("hermetic_entry_point")
def test_uploader_builds_and_uploads_the_mini_file_under_its_own_key(monkeypatch, tmp_path):
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(tmp_path / "absent.json"))
    monkeypatch.setenv("NBA_SHEET_RUN_RESULTS_FILE", str(tmp_path / "absent_run_results.json"))
    save_nfl_rows(config.nfl_saved_path("Mini"), "Mini", FETCHED, [mini("Early Slate", "SEA", "LAR")])
    client = FakeClient()

    snapshot_upload.run_cli([], make_client=lambda _: client, load_schedule=lambda *_: None)

    (put,) = client.puts
    assert put["Key"] == "nfl_mini.json"
    assert json.loads(put["Body"])["players"][0]["slate"] == "Early Slate"
    assert config.nfl_dashboard_path("Mini").read_bytes() == put["Body"]
