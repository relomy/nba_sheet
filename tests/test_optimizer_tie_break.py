"""Exact-score ties break on highest total salary, then lowest player ID (see GLOSSARY.md)."""

import pytest

from nba_sheet.services.implementations.optimizer import Optimizer

CONSTRAINTS = dict.fromkeys(("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"), 1)


def _slate(utils: dict[str, int]) -> dict[str, dict]:
    """Seven fixed starters plus several SF candidates that tie on score and compete for the last slot."""
    fixed = {
        "PG1": ("PG", 30),
        "SG1": ("SG", 29),
        "SF1": ("SF", 28),
        "PF1": ("PF", 27),
        "C1": ("C", 26),
        "G1": ("PG", 25),
        "F1": ("PF", 24),
    }
    players = {
        name: {"DK Salary": "5000", "DK Position": pos, "DK Points": points, "Team": "A"}
        for name, (pos, points) in fixed.items()
    }
    for name, salary in utils.items():
        players[name] = {"DK Salary": str(salary), "DK Position": "SF", "DK Points": 23, "Team": "B"}
    return players


def _names(players: dict[str, dict]) -> set[str]:
    lineup = Optimizer(players, CONSTRAINTS).get_optimal_lineup()
    assert lineup
    return {player["Name"] for player in lineup["Lineup"]}


@pytest.mark.parametrize("utils", [{"U1": 5000, "U2": 6000}, {"U2": 6000, "U1": 5000}])
def test_tied_score_prefers_higher_salary(utils: dict[str, int]) -> None:
    assert _names(_slate(utils)) == {"PG1", "SG1", "SF1", "PF1", "C1", "G1", "F1", "U2"}


@pytest.mark.parametrize(
    "utils",
    [{"U1": 5000, "U2": 5000, "U3": 5000}, {"U3": 5000, "U2": 5000, "U1": 5000}],
)
def test_tied_score_and_salary_prefers_lowest_player_id(utils: dict[str, int]) -> None:
    assert _names(_slate(utils)) == {"PG1", "SG1", "SF1", "PF1", "C1", "G1", "F1", "U1"}


def test_salary_tie_break_never_overrides_a_better_score() -> None:
    players = _slate({"U1": 5000, "U2": 6000})
    players["U1"]["DK Points"] = 23.5

    assert "U1" in _names(players)


def test_three_way_tie_prefers_highest_salary() -> None:
    assert "U3" in _names(_slate({"U1": 5000, "U2": 6000, "U3": 7000}))


def test_top_lineups_apply_the_tie_break_at_every_rank() -> None:
    lineups = Optimizer(_slate({"U1": 5000, "U2": 6000, "U3": 7000}), CONSTRAINTS).get_top_lineups(
        count=2, min_lineup_diff=1
    )

    assert [{player["Name"] for player in lineup["Lineup"]} & {"U1", "U2", "U3"} for lineup in lineups] == [
        {"U3"},
        {"U2"},
    ]
