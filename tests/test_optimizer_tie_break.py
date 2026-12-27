"""Exact-score ties break on highest total salary, then lowest player ID (see GLOSSARY.md)."""

import logging

import pytest

from nba_sheet.services.implementations.optimizer import Optimizer
from tests.optimizer_tie_helpers import ZERO_PROJECTION_ID, starter_ids, tie_rows

CONSTRAINTS = dict.fromkeys(("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"), 1)


def _players(candidates: dict[str, int], open_slots: int = 1) -> dict[str, dict]:
    return {
        player_id: {"DK Salary": str(salary), "DK Position": position, "DK Points": projection, "Team": "A"}
        for player_id, position, salary, projection in tie_rows(candidates, open_slots)
    }


def _names(players: dict[str, dict]) -> set[str]:
    lineup = Optimizer(players, CONSTRAINTS).get_optimal_lineup()
    assert lineup
    return {player["Name"] for player in lineup["Lineup"]}


@pytest.mark.parametrize("candidates", [{"U1": 5000, "U2": 6000}, {"U2": 6000, "U1": 5000}])
def test_tied_score_prefers_higher_salary(candidates: dict[str, int]) -> None:
    assert _names(_players(candidates)) == starter_ids() | {"U2"}


@pytest.mark.parametrize(
    "candidates",
    [{"U1": 5000, "U2": 5000, "U3": 5000}, {"U3": 5000, "U2": 5000, "U1": 5000}],
)
def test_tied_score_and_salary_prefers_lowest_player_id(candidates: dict[str, int]) -> None:
    assert _names(_players(candidates)) == starter_ids() | {"U1"}


@pytest.mark.parametrize(
    "candidates",
    [
        {"U1": 5000, "U2": 5000, "U3": 5000, "U4": 5000},
        {"U3": 5000, "U1": 5000, "U2": 5000, "U4": 5000},
        {"U3": 5000, "U4": 5000, "U1": 5000, "U2": 5000},
    ],
)
def test_two_open_slots_take_the_two_lowest_player_ids(candidates: dict[str, int]) -> None:
    assert _names(_players(candidates, open_slots=2)) == starter_ids(2) | {"U1", "U2"}


def test_zero_projection_player_never_fills_a_slot_even_with_the_top_salary() -> None:
    assert ZERO_PROJECTION_ID not in _names(_players({"U1": 5000, "U2": 5000}))


def test_salary_tie_break_never_overrides_a_better_score() -> None:
    players = _players({"U1": 5000, "U2": 6000})
    players["U1"]["DK Points"] = 23.5

    assert "U1" in _names(players)


def test_three_way_tie_prefers_highest_salary() -> None:
    assert "U3" in _names(_players({"U1": 5000, "U2": 6000, "U3": 7000}))


def test_top_lineups_apply_the_tie_break_at_every_rank() -> None:
    lineups = Optimizer(_players({"U1": 5000, "U2": 6000, "U3": 7000}), CONSTRAINTS).get_top_lineups(
        count=2, min_lineup_diff=1
    )

    assert [{player["Name"] for player in lineup["Lineup"]} & {"U1", "U2", "U3"} for lineup in lineups] == [
        {"U3"},
        {"U2"},
    ]


def test_failed_salary_stage_logs_a_warning_and_keeps_the_best_score_lineup(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    optimizer = Optimizer(_players({"U1": 5000, "U2": 6000}), CONSTRAINTS)
    extract = optimizer.extract_optimal_lineup
    calls = []

    def fail_after_first_solve(*args, **kwargs):
        calls.append(1)
        return extract(*args, **kwargs) if len(calls) == 1 else None

    monkeypatch.setattr(optimizer, "extract_optimal_lineup", fail_after_first_solve)
    with caplog.at_level(logging.WARNING):
        lineup = optimizer.get_optimal_lineup()

    assert lineup
    assert {player["Name"] for player in lineup["Lineup"]} >= starter_ids()
    assert [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING] == [
        "Lineup tie-break solve returned no lineup (status=Optimal).",
        "Lineup tie-break solve returned no lineup (status=Optimal).",
    ]


def _status_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [m for m in (r.getMessage() for r in caplog.records) if m.startswith("Optimization solve status=")]


def test_expected_tie_break_infeasible_solves_log_no_status_lines(caplog: pytest.LogCaptureFixture) -> None:
    optimizer = Optimizer(_players({"U1": 5000}), CONSTRAINTS)
    with caplog.at_level(logging.DEBUG):
        lineups = optimizer.get_top_lineups(count=1, min_lineup_diff=1)

    assert len(lineups) == 1
    assert _status_lines(caplog) == []


def test_first_stage_infeasible_solve_still_logs_its_status(caplog: pytest.LogCaptureFixture) -> None:
    optimizer = Optimizer(_players({"U1": 5000}), CONSTRAINTS)
    with caplog.at_level(logging.DEBUG):
        lineups = optimizer.get_top_lineups(count=2, min_lineup_diff=1)

    assert len(lineups) == 1
    assert _status_lines(caplog) == ["Optimization solve status=Infeasible"]
