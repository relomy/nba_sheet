import datetime
from typing import cast
from zoneinfo import ZoneInfo

from services.lineup_handler import process_lineups
from services.lineup_pipeline import optimize_lineups
from services.pipeline_types import SetupData
from services.player_deltas_service import save_projection_data


class _SheetStub:
    def get_ignored_players(self):
        return []

    def get_required_players(self):
        return []


def _make_player(name, pos, team, points, salary=5000):
    return {
        "Team": team,
        "DK Position": pos,
        "DK Salary": str(salary),
        "Minutes": 30.0,
        "DK Points": float(points),
    }


def _baseline_data():
    return {
        "PG1": _make_player("PG1", "PG", "AAA", 32),
        "SG1": _make_player("SG1", "SG", "BBB", 31),
        "SF1": _make_player("SF1", "SF", "CCC", 30),
        "PF1": _make_player("PF1", "PF", "DDD", 29),
        "C1": _make_player("C1", "C", "EEE", 28),
        "G1": _make_player("G1", "PG", "FFF", 27),
        "F1": _make_player("F1", "SF", "GGG", 26),
        "U1": _make_player("U1", "SF", "HHH", 25),
    }


def _tipoffs():
    base = datetime.datetime(2026, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    return {tm: base for tm in ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH"]}


def _matchups():
    return {tm: f"{tm}@{tm}" for tm in ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH"]}


def test_optimize_and_process_lineups_adds_deltas(temp_metric_cache, temp_lineup_file):
    # Seed previous projection data to generate deltas
    previous = {name: {"DK Points": 20.0, "Minutes": 25.0} for name in _baseline_data().keys()}
    save_projection_data("DK Points", previous)

    setup_data = cast(
        SetupData,
        {
            "sheet": _SheetStub(),
            "ignored_players": [],
            "required_players": [],
        },
    )

    optimal = optimize_lineups(
        data_dict=_baseline_data(),
        combined_dict={},
        flabs_dict={},
        etr_data_available=True,
        setup_data=setup_data,
        team_tipoffs=_tipoffs(),
        team_matchups=_matchups(),
    )

    changes = process_lineups(optimal)
    assert changes, "Expected lineup changes to be detected on first run"

    for lineup in optimal.values():
        for player in lineup.get("Lineup", []):
            assert player.get("delta_points"), "delta_points should be populated"
            assert player.get("delta_minutes"), "delta_minutes should be populated"
