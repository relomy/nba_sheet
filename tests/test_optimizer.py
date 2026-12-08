import platform
import subprocess
from pathlib import Path

import pulp as pl
import pytest

from nba_sheet.services.implementations.optimizer import Optimizer
from nba_sheet.services.projections.parsing import parse_metric
from nba_sheet.services.types import LineupResult


def test_optimizer_macos_arm64_requires_native_cbc_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(platform, "system", lambda: "Darwin")
    monkeypatch.setattr(platform, "machine", lambda: "arm64")
    monkeypatch.setenv("PATH", "")
    optimizer = Optimizer({}, {"G": 0, "F": 0, "UTIL": 0})

    with pytest.raises(pl.PulpSolverError, match="brew install cbc.*PATH"):
        optimizer.get_optimal_lineup()


@pytest.mark.parametrize(
    ("system", "machine", "expected_executable"),
    [
        ("Darwin", "arm64", "cbc"),
        ("Darwin", "x86_64", pl.PULP_CBC_CMD.pulp_cbc_path),
        ("Linux", "x86_64", pl.PULP_CBC_CMD.pulp_cbc_path),
        ("Linux", "aarch64", pl.PULP_CBC_CMD.pulp_cbc_path),
        ("Windows", "AMD64", pl.PULP_CBC_CMD.pulp_cbc_path),
    ],
)
def test_optimizer_uses_platform_cbc_and_preserves_execution_failures(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    system: str,
    machine: str,
    expected_executable: str,
) -> None:
    monkeypatch.setattr(platform, "system", lambda: system)
    monkeypatch.setattr(platform, "machine", lambda: machine)
    cbc = tmp_path / "cbc"
    cbc.write_text("unusable CBC executable")
    cbc.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    attempted_executables = []
    launch_error = OSError("CBC could not execute")

    def fail_to_launch(args, **kwargs):
        attempted_executables.append(args[0])
        raise launch_error

    monkeypatch.setattr(subprocess, "Popen", fail_to_launch)
    optimizer = Optimizer({}, {"G": 0, "F": 0, "UTIL": 0})

    with pytest.raises(OSError, match="CBC could not execute") as error:
        optimizer.get_optimal_lineup()

    assert error.value is launch_error
    assert attempted_executables == [expected_executable]


def test_optimizer_builds_lineup() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert len(lineup["Lineup"]) == 8


def test_optimizer_requires_players() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points", required_players=["PG1"])
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    names = [p["Name"] for p in lineup["Lineup"]]
    assert "PG1" in names


def test_optimizer_ignores_players() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
        "PG2": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 22, "Team": "I"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points", ignored_players=["PG1"])
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    names = [p["Name"] for p in lineup["Lineup"]]
    assert "PG1" not in names


def test_optimizer_infeasible_returns_none() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
    }
    constraints = {
        "PG": 2,
        "SG": 0,
        "SF": 0,
        "PF": 0,
        "C": 0,
        "G": 0,
        "F": 0,
        "UTIL": 0,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    # current behavior: pulp returns not optimal -> get_optimal_lineup returns None
    assert lineup is None


def test_optimizer_allows_zero_salary_players() -> None:
    players = {
        "PG1": {"DK Salary": "0", "DK Position": "PG", "DK Points": 50, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 10, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 9, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 8, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 7, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 6, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 5, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 4, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    names = [p["Name"] for p in lineup["Lineup"]]
    # current behavior: zero-salary players are still eligible
    assert "PG1" in names  # zero salary not filtered out


def test_optimizer_uses_selected_metric_values() -> None:
    players = {
        "PG1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": 10,
            "Alt": 30,
            "Team": "A",
        },
        "SG1": {
            "DK Salary": "5000",
            "DK Position": "SG",
            "DK Points": 20,
            "Alt": 5,
            "Team": "B",
        },
        "SF1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": 15,
            "Alt": 25,
            "Team": "C",
        },
        "PF1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": 12,
            "Alt": 24,
            "Team": "D",
        },
        "C1": {
            "DK Salary": "5000",
            "DK Position": "C",
            "DK Points": 11,
            "Alt": 23,
            "Team": "E",
        },
        "G1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": 9,
            "Alt": 22,
            "Team": "F",
        },
        "F1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": 8,
            "Alt": 21,
            "Team": "G",
        },
        "U1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": 7,
            "Alt": 20,
            "Team": "H",
        },
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="Alt")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    total_alt = parse_metric(dict(lineup)["Total Alt"])
    # ensure scoring uses Alt metric; DK total not present
    assert total_alt > 0
    assert "Total DK Points" not in lineup


def test_optimizer_handles_salary_with_commas() -> None:
    players = {
        "PG1": {
            "DK Salary": "5,000",
            "DK Position": "PG",
            "DK Points": 30,
            "Team": "A",
        },
        "SG1": {
            "DK Salary": "5,000",
            "DK Position": "SG",
            "DK Points": 29,
            "Team": "B",
        },
        "SF1": {
            "DK Salary": "5,000",
            "DK Position": "SF",
            "DK Points": 28,
            "Team": "C",
        },
        "PF1": {
            "DK Salary": "5,000",
            "DK Position": "PF",
            "DK Points": 27,
            "Team": "D",
        },
        "C1": {"DK Salary": "5,000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5,000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5,000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5,000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert lineup["Total Salary"] == 40000


def _top_n_constraints() -> dict[str, int]:
    return {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }


def _lineup_player_names(lineup: LineupResult) -> set[str]:
    return {player["Name"] for player in lineup["Lineup"]}


def test_optimizer_get_top_lineups_returns_requested_count_when_feasible() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 50, "Team": "A"},
        "PG2": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 49, "Team": "B"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 48, "Team": "C"},
        "SG2": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 47, "Team": "D"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 46, "Team": "E"},
        "SF2": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 45, "Team": "F"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 44, "Team": "G"},
        "PF2": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 43, "Team": "H"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 42, "Team": "I"},
        "C2": {"DK Salary": "5000", "DK Position": "C", "DK Points": 41, "Team": "J"},
        "G1": {"DK Salary": "5000", "DK Position": "PG/SG", "DK Points": 40, "Team": "K"},
        "F1": {"DK Salary": "5000", "DK Position": "SF/PF", "DK Points": 39, "Team": "L"},
        "U1": {"DK Salary": "5000", "DK Position": "PG/SG/SF/PF", "DK Points": 38, "Team": "M"},
    }
    optimizer = Optimizer(players, _top_n_constraints(), scoring_metric="DK Points")

    lineups = optimizer.get_top_lineups(count=3, min_lineup_diff=2)

    assert len(lineups) == 3
    assert all(len(lineup["Lineup"]) == 8 for lineup in lineups)


def test_optimizer_get_top_lineups_enforces_overlap_cap() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 50, "Team": "A"},
        "PG2": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 49, "Team": "B"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 48, "Team": "C"},
        "SG2": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 47, "Team": "D"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 46, "Team": "E"},
        "SF2": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 45, "Team": "F"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 44, "Team": "G"},
        "PF2": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 43, "Team": "H"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 42, "Team": "I"},
        "C2": {"DK Salary": "5000", "DK Position": "C", "DK Points": 41, "Team": "J"},
        "G1": {"DK Salary": "5000", "DK Position": "PG/SG", "DK Points": 40, "Team": "K"},
        "F1": {"DK Salary": "5000", "DK Position": "SF/PF", "DK Points": 39, "Team": "L"},
        "U1": {"DK Salary": "5000", "DK Position": "PG/SG/SF/PF", "DK Points": 38, "Team": "M"},
    }
    optimizer = Optimizer(players, _top_n_constraints(), scoring_metric="DK Points")

    lineups = optimizer.get_top_lineups(count=3, min_lineup_diff=2)
    lineup_sets = [_lineup_player_names(lineup) for lineup in lineups]

    assert len(lineup_sets) == 3
    for index, lineup_a in enumerate(lineup_sets):
        for lineup_b in lineup_sets[index + 1 :]:
            assert len(lineup_a & lineup_b) <= 6


def test_optimizer_get_top_lineups_returns_partial_results_when_infeasible() -> None:
    players = {
        "PG1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 30, "Team": "A"},
        "SG1": {"DK Salary": "5000", "DK Position": "SG", "DK Points": 29, "Team": "B"},
        "SF1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 28, "Team": "C"},
        "PF1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 27, "Team": "D"},
        "C1": {"DK Salary": "5000", "DK Position": "C", "DK Points": 26, "Team": "E"},
        "G1": {"DK Salary": "5000", "DK Position": "PG", "DK Points": 25, "Team": "F"},
        "F1": {"DK Salary": "5000", "DK Position": "PF", "DK Points": 24, "Team": "G"},
        "U1": {"DK Salary": "5000", "DK Position": "SF", "DK Points": 23, "Team": "H"},
    }
    optimizer = Optimizer(players, _top_n_constraints(), scoring_metric="DK Points")

    lineups = optimizer.get_top_lineups(count=5, min_lineup_diff=2)

    assert len(lineups) == 1
    assert _lineup_player_names(lineups[0]) == {"PG1", "SG1", "SF1", "PF1", "C1", "G1", "F1", "U1"}


def test_optimizer_parses_metric_percent_values() -> None:
    players = {
        "PG1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": "10%",
            "Team": "A",
        },
        "SG1": {
            "DK Salary": "5000",
            "DK Position": "SG",
            "DK Points": "10%",
            "Team": "B",
        },
        "SF1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": "10%",
            "Team": "C",
        },
        "PF1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": "10%",
            "Team": "D",
        },
        "C1": {
            "DK Salary": "5000",
            "DK Position": "C",
            "DK Points": "10%",
            "Team": "E",
        },
        "G1": {
            "DK Salary": "5000",
            "DK Position": "PG",
            "DK Points": "10%",
            "Team": "F",
        },
        "F1": {
            "DK Salary": "5000",
            "DK Position": "PF",
            "DK Points": "10%",
            "Team": "G",
        },
        "U1": {
            "DK Salary": "5000",
            "DK Position": "SF",
            "DK Points": "10%",
            "Team": "H",
        },
    }
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    optimizer = Optimizer(players, constraints, scoring_metric="DK Points")
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    assert lineup["Total DK Points"] > 0
