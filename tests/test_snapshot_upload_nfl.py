"""The uploader builds the NFL files from the saved rows and uploads up to three files (made-up players only)."""

import json
import logging
from datetime import UTC, datetime

import pytest

from nba_sheet import config
from nba_sheet.cli import snapshot_upload
from nba_sheet.services import nfl_dashboard
from nba_sheet.services.nfl_saved import NflSavedError, save_nfl_rows
from tests.snapshot_upload_helpers import FakeClient

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

TIME = datetime(2026, 12, 18, 0, 36, 57, tzinfo=UTC)
MAIN = [
    {
        "player": "Sample Quarterback",
        "position": "QB",
        "team": "KC",
        "opponent": "DEN",
        "salary": 8800,
        "projection": 22.5,
        "floor": 0,
        "ceiling": 30,
        "smallOwnership": 14.4,
        "largeOwnership": None,
        "playerId": 1,
    },
]
SHOWDOWN = [
    {
        "player": "Zed Receiver",
        "position": "WR",
        "team": "DEN",
        "slate": "KC@DEN",
        "site": "DK",
        "salary": 5000,
        "projection": 10,
        "ceiling": 20,
        "totalOwnership": 0,
        "cptOwnership": 3.5,
        "cptSalary": 7500,
        "cptProjection": 15,
    },
]


@pytest.fixture
def nba_snapshot(monkeypatch, tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_text("nba")
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(path))
    monkeypatch.setenv("NBA_SHEET_RUN_RESULTS_FILE", str(tmp_path / "absent_run_results.json"))
    return path


def run(client=None, **seams):
    client = client or FakeClient()
    snapshot_upload.run_cli([], make_client=lambda settings: client, **seams)
    return client


def bodies(client):
    return {put["Key"]: put["Body"] for put in client.puts}


def test_builds_both_nfl_files_from_saved_rows_and_uploads_all_three(nba_snapshot):
    save_nfl_rows(config.nfl_saved_path("Main"), "Main", TIME, MAIN)
    save_nfl_rows(config.nfl_saved_path("Showdown"), "Showdown", TIME, SHOWDOWN)

    client = run()

    uploaded = bodies(client)
    assert list(uploaded) == ["browser_snapshot.json", "nfl_main.json", "nfl_showdown.json"]
    assert json.loads(uploaded["nfl_main.json"]) == {
        "version": 1,
        "source": "Main",
        "time": "2026-12-18T00:36:57+00:00",
        "time_kind": "etr_updated_at",
        "players": [
            {
                "player": "Sample Quarterback",
                "position": "QB",
                "team": "KC",
                "opponent": "DEN",
                "salary": 8800,
                "projection": 22.5,
                "floor": 0,
                "ceiling": 30,
                "small_own": 14.4,
                "large_own": None,
                "points_per_1k": 2.56,
            }
        ],
    }
    showdown = json.loads(uploaded["nfl_showdown.json"])
    assert showdown["time_kind"] == "fetched_at"
    assert showdown["players"] == [
        {
            "player": "Zed Receiver",
            "position": "WR",
            "team": "DEN",
            "slate": "KC@DEN",
            "salary": 5000,
            "projection": 10,
            "ceiling": 20,
            "total_own": 0,
            "cpt_own": 3.5,
            "cpt_salary": 7500,
            "cpt_projection": 15,
            "points_per_1k": 2.0,
        }
    ]
    assert config.nfl_dashboard_path("Main").read_bytes() == uploaded["nfl_main.json"]


def test_builder_change_reaches_the_next_run_with_no_new_fetch(nba_snapshot):
    save_nfl_rows(config.nfl_saved_path("Main"), "Main", TIME, MAIN)
    first = bodies(run())["nfl_main.json"]

    changed = bodies(run(build_nfl=lambda saved: nfl_dashboard.build_nfl_file(saved).upper()))

    assert changed["nfl_main.json"] == first.upper()


def test_building_twice_is_byte_identical_and_time_never_moves(nba_snapshot):
    save_nfl_rows(config.nfl_saved_path("Showdown"), "Showdown", TIME, SHOWDOWN)

    first = bodies(run())["nfl_showdown.json"]
    second = bodies(run())["nfl_showdown.json"]

    assert first == second
    assert json.loads(second)["time"] == TIME.isoformat()


def test_missing_nfl_files_are_logged_and_the_snapshot_still_uploads(nba_snapshot, caplog):
    caplog.set_level(logging.INFO)

    client = run()

    assert list(bodies(client)) == ["browser_snapshot.json"]
    assert (
        caplog.messages.count(
            f"NFL_UPLOAD_SKIPPED reason=file_missing key=nfl_main.json path={config.nfl_dashboard_path('Main')}"
        )
        == 1
    )
    assert any(m.startswith("NFL_FILE_SKIPPED source=Showdown reason=nfl_saved_missing") for m in caplog.messages)


def test_an_unbuildable_file_uploads_its_last_good_build_then_exits_nonzero(nba_snapshot, caplog):
    save_nfl_rows(config.nfl_saved_path("Main"), "Main", TIME, MAIN)
    save_nfl_rows(config.nfl_saved_path("Showdown"), "Showdown", TIME, SHOWDOWN)
    config.nfl_dashboard_path("Main").write_text("last good")

    def explode(saved):
        if saved.source == "Main":
            raise RuntimeError("builder bug")
        return "ok"

    client = FakeClient()
    with pytest.raises(RuntimeError, match="builder bug"):
        run(client, build_nfl=explode)

    assert bodies(client) == {
        "browser_snapshot.json": b"nba",
        "nfl_main.json": b"last good",
        "nfl_showdown.json": b"ok",
    }
    assert "NFL_FILE_FAILED source=Main" in caplog.text


def test_unreadable_saved_rows_are_a_failed_build_that_uploads_the_last_good_file_then_exits_nonzero(
    nba_snapshot, caplog
):
    save_nfl_rows(config.nfl_saved_path("Showdown"), "Showdown", TIME, SHOWDOWN)
    config.nfl_saved_path("Main").write_text("{corrupt")
    config.nfl_dashboard_path("Main").write_text("last good")
    client = FakeClient()

    with pytest.raises(NflSavedError):
        run(client)

    assert bodies(client)["nfl_main.json"] == b"last good"
    assert "nfl_showdown.json" in bodies(client)
    assert "NFL_FILE_FAILED source=Main" in caplog.text


def test_a_failed_upload_does_not_stop_the_rest_and_still_exits_nonzero(nba_snapshot):
    save_nfl_rows(config.nfl_saved_path("Main"), "Main", TIME, MAIN)
    save_nfl_rows(config.nfl_saved_path("Showdown"), "Showdown", TIME, SHOWDOWN)
    error = RuntimeError("AccessDenied")

    class FlakyClient(FakeClient):
        def put_object(self, **kwargs):
            if kwargs["Key"] == "browser_snapshot.json":
                raise error
            super().put_object(**kwargs)

    client = FlakyClient()
    with pytest.raises(RuntimeError) as raised:
        run(client)

    assert raised.value is error
    assert list(bodies(client)) == ["nfl_main.json", "nfl_showdown.json"]


@pytest.mark.parametrize("source", ["Main", "Showdown"])
def test_the_web_example_data_has_the_builders_shape(source):
    from pathlib import Path

    from nba_sheet.services.nfl_saved import NflSaved

    example = json.loads(Path(f"web/fixtures/synthetic-nfl-{source.lower()}.json").read_text())
    built = json.loads(nfl_dashboard.build_nfl_file(NflSaved(source, TIME, [{"player": "x"}])))

    assert {k: v for k, v in example.items() if k != "players"} | {"time": built["time"]} == {
        k: v for k, v in built.items() if k != "players"
    }
    # A kickoff is the one field the builder adds only when the schedule has the game.
    assert all(set(player) - {"kickoff"} == set(built["players"][0]) for player in example["players"])


def test_values_the_page_cannot_read_become_blank_and_nameless_rows_are_dropped(nba_snapshot):
    odd = [
        {"player": "Texty Player", "salary": "7000", "projection": "12.5", "floor": "n/a", "ceiling": float("nan")},
        {"player": None, "salary": 5000, "projection": 9},
    ]
    save_nfl_rows(config.nfl_saved_path("Main"), "Main", TIME, odd)

    uploaded = bodies(run())["nfl_main.json"]

    assert "NaN" not in uploaded.decode()
    (player,) = json.loads(uploaded)["players"]
    assert player["player"] == "Texty Player"
    assert (player["salary"], player["projection"], player["floor"], player["ceiling"]) == (7000, 12.5, None, None)
    assert player["points_per_1k"] == 1.79


def test_run_adds_kickoffs_from_the_schedule_and_publishes_without_one(nba_snapshot, monkeypatch):
    from nba_sheet.services.nfl_schedule import parse_schedule
    from tests.nfl_schedule_helpers import schedule_csv

    save_nfl_rows(config.nfl_saved_path("Main"), "Main", datetime(2026, 12, 26, 12, tzinfo=UTC), MAIN)
    schedule = parse_schedule(schedule_csv("g,2026,REG,17,2026-12-27,Sunday,13:00,DEN,KC"))

    monkeypatch.setattr(snapshot_upload, "load_schedule", lambda *_: schedule)
    with_times = json.loads(bodies(run())["nfl_main.json"])["players"][0]
    monkeypatch.setattr(snapshot_upload, "load_schedule", lambda *_: None)
    without = json.loads(bodies(run())["nfl_main.json"])["players"][0]

    assert with_times["kickoff"] == "2026-12-27T18:00:00+00:00"
    assert "kickoff" not in without
