import json
from pathlib import Path

from nba_sheet.services.implementations.optimizer import Optimizer


def test_browser_synthetic_slate_matches_python_optimizer_objective() -> None:
    fixture_path = Path(__file__).parents[1] / "web" / "fixtures" / "synthetic-slate.json"
    fixture = json.loads(fixture_path.read_text())
    players = {
        player["name"]: {
            "DK Salary": str(player["salary"]),
            "DK Position": "/".join(player["positions"]),
            "DK Points": player["projection"],
            "Team": player["team"],
            "Minutes": player["minutes"],
        }
        for player in fixture
    }
    constraints = {"PG": 1, "SG": 1, "SF": 1, "PF": 1, "C": 1, "G": 1, "F": 1, "UTIL": 1}

    result = Optimizer(players, constraints).get_optimal_lineup()

    assert result is not None
    assert result["Total DK Points"] == 254.3
    assert result["Total Salary"] == 50000
    assert len(result["Lineup"]) == 8


def test_browser_lock_and_exclusion_match_python_optimizer_feasibility_and_objective() -> None:
    fixture_path = Path(__file__).parents[1] / "web" / "fixtures" / "synthetic-slate.json"
    fixture = json.loads(fixture_path.read_text())
    players = {
        player["name"]: {
            "DK Salary": str(player["salary"]),
            "DK Position": "/".join(player["positions"]),
            "DK Points": player["projection"],
            "Team": player["team"],
        }
        for player in fixture
    }
    constraints = {"PG": 1, "SG": 1, "SF": 1, "PF": 1, "C": 1, "G": 1, "F": 1, "UTIL": 1}

    result = Optimizer(
        players,
        constraints,
        required_players=["Tyrese Maxey"],
        ignored_players=["Nikola Jokic"],
    ).get_optimal_lineup()

    assert result is not None
    assert result["Total DK Points"] == 251.6
    assert result["Total Salary"] == 50000
    assert "Tyrese Maxey" in [player["Name"] for player in result["Lineup"]]
    assert "Nikola Jokic" not in [player["Name"] for player in result["Lineup"]]
