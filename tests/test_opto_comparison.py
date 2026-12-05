"""The Opto comparison: Swaps, Moves, Rebuild and the Opto total for a pair of Optos."""

from __future__ import annotations

from typing import cast

import pytest

from nba_sheet.services.opto_comparison import (
    Move,
    compare_optos,
    opto_total,
    same_player_names,
    same_players_and_salaries,
)
from nba_sheet.services.types import LineupEntry, LineupResult
from tests.lineup_notification_helpers import lineup_entry, opto

METRIC = "ETR DK Points"
SLOTS = ["PG", "SG", "SF", "PF", "C"]


def _entry(name: str, slot: str, *, salary: int = 5000) -> LineupEntry:
    return lineup_entry(METRIC, name, slot, 10.0, salary=salary)


def _opto(*players: str) -> LineupResult:
    """An Opto with ``players`` in slot order, 10 points each."""
    return opto(METRIC, [_entry(name, SLOTS[index]) for index, name in enumerate(players)])


def _with_total(lineup: LineupResult, total: object) -> LineupResult:
    return cast(LineupResult, {**lineup, f"Total {METRIC}": total})


def _names(entries: list[LineupEntry]) -> list[str]:
    return [entry["Name"] for entry in entries]


def test_a_replaced_player_is_a_swap_in_and_a_swap_out() -> None:
    comparison = compare_optos(METRIC, _opto("A", "B"), _opto("A", "X"))

    assert (_names(comparison.swaps_in), _names(comparison.swaps_out), comparison.moves) == (["X"], ["B"], [])
    assert comparison.has_swaps
    assert comparison.has_baseline


def test_a_player_who_only_changed_slot_is_a_move_not_a_swap() -> None:
    comparison = compare_optos(METRIC, _opto("A", "B"), _opto("B", "A"))

    assert (comparison.swaps_in, comparison.swaps_out) == ([], [])
    assert comparison.moves == [Move("B", from_slot="SG", to_slot="PG"), Move("A", from_slot="PG", to_slot="SG")]
    assert not comparison.has_swaps


def test_a_swap_can_push_a_staying_player_into_a_move() -> None:
    comparison = compare_optos(METRIC, _opto("A", "B", "C"), _opto("X", "A", "C"))

    assert (_names(comparison.swaps_in), _names(comparison.swaps_out)) == (["X"], ["B"])
    assert comparison.moves == [Move("A", from_slot="PG", to_slot="SG")]


@pytest.mark.parametrize(("swaps", "rebuild"), [(3, False), (4, True)])
def test_a_rebuild_is_more_than_3_swaps(swaps: int, rebuild: bool) -> None:
    old = ["A", "B", "C", "D", "E"]
    new = [f"New {name}" if index < swaps else name for index, name in enumerate(old)]

    comparison = compare_optos(METRIC, _opto(*old), _opto(*new))

    assert (len(comparison.swaps_in), comparison.moves, comparison.is_rebuild) == (swaps, [], rebuild)


def test_a_rebuild_counts_the_players_who_entered() -> None:
    """An Opto can gain players (the optimizer drops players with no points), so fewer may leave than enter."""
    comparison = compare_optos(METRIC, _opto("A"), _opto("W", "X", "Y", "Z"))

    assert (len(comparison.swaps_in), len(comparison.swaps_out), comparison.is_rebuild) == (4, 1, True)


@pytest.mark.parametrize("baseline", [None, cast(LineupResult, {})], ids=["none", "empty"])
def test_without_a_baseline_every_player_enters_and_there_is_no_total_change(baseline: LineupResult | None) -> None:
    comparison = compare_optos(METRIC, baseline, _opto("A", "B"))

    assert (_names(comparison.swaps_in), comparison.swaps_out, comparison.moves) == (["A", "B"], [], [])
    assert (comparison.total, comparison.baseline_total, comparison.total_change) == (20.0, None, None)
    assert not comparison.has_baseline


def test_a_baseline_without_players_has_a_total_but_is_not_a_baseline_with_players() -> None:
    comparison = compare_optos(METRIC, _with_total(cast(LineupResult, {"Lineup": []}), 90.0), _opto("A"))

    assert (comparison.has_baseline, comparison.baseline_total, comparison.total_change) == (False, 90.0, -80.0)


def test_the_total_change_is_the_new_total_minus_the_baseline_total() -> None:
    comparison = compare_optos(METRIC, _with_total(_opto("A"), 100.0), _with_total(_opto("B"), 107.5))

    assert (comparison.baseline_total, comparison.total, comparison.total_change) == (100.0, 107.5, 7.5)


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        pytest.param(266.9, 266.9, id="wins_over_the_players_sum"),
        pytest.param(" 12.5 ", 12.5, id="string_is_parsed"),
        pytest.param("n/a", 0.0, id="unparseable_string_is_zero"),
        pytest.param(None, 0.0, id="empty_is_zero_not_the_sum"),
    ],
)
def test_the_opto_total_is_the_stored_total(stored: object, expected: float) -> None:
    assert opto_total(_with_total(_opto("A", "B"), stored), METRIC) == expected


def test_only_an_opto_without_a_stored_total_sums_its_players() -> None:
    players = [
        _entry("A", "PG"),
        cast(LineupEntry, {"Name": "B", "Position": "SG", METRIC: "7.5"}),
        cast(LineupEntry, {"Name": "C", "Position": "SF"}),
    ]

    assert opto_total(cast(LineupResult, {"Lineup": players}), METRIC) == 17.5


A, B, X = _entry("A", "PG"), _entry("B", "SG"), _entry("X", "SG")
UNNAMED = cast(LineupEntry, {"Name": "", "Position": "SF", "Salary": 3000})


@pytest.mark.parametrize(
    ("old", "new", "same_names", "same_salaries", "has_swaps"),
    [
        pytest.param([A, B], [_entry("B", "PG"), _entry("A", "SG")], True, True, False, id="slots_changed"),
        pytest.param([A, B], [A, _entry("B", "SG", salary=5100)], True, False, False, id="salary_changed"),
        pytest.param([A, B], [A, X], False, False, True, id="player_swapped"),
        pytest.param([], [], True, False, False, id="both_empty"),
        pytest.param([A, UNNAMED], [A], True, False, True, id="unnamed_player"),
    ],
)
def test_the_three_same_lineup_tests_stay_distinct(
    old: list[LineupEntry], new: list[LineupEntry], same_names: bool, same_salaries: bool, has_swaps: bool
) -> None:
    """``same_player_names`` and ``has_swaps`` disagree only over a player without a name."""
    baseline = cast(LineupResult, {"Lineup": old}) if old else None
    comparison = compare_optos(METRIC, baseline, cast(LineupResult, {"Lineup": new}))

    assert (same_player_names(old, new), same_players_and_salaries(old, new), comparison.has_swaps) == (
        same_names,
        same_salaries,
        has_swaps,
    )
