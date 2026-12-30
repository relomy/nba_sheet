"""How many solves the tie-break costs, and that its fallback for many ties is exact."""

import pytest

from nba_sheet.services.implementations import optimizer as optimizer_module
from nba_sheet.services.implementations.optimizer import CLASSIC_SLOTS, Optimizer
from tests.optimizer_tie_helpers import starter_ids, tie_rows

CONSTRAINTS = dict.fromkeys(CLASSIC_SLOTS, 1)


class CountingOptimizer(Optimizer):
    solves = 0

    def solve_problem(self) -> None:
        self.solves += 1
        super().solve_problem()


def _solve(candidates: int, open_slots: int) -> tuple[set[str], int]:
    """Solve a slate of `candidates` fully tied players competing for `open_slots` slots."""
    rows = tie_rows({f"U{index:02d}": 5000 for index in range(candidates)}, open_slots)
    players = {
        player_id: {"DK Salary": str(salary), "DK Position": position, "DK Points": projection}
        for player_id, position, salary, projection in reversed(rows)
    }
    optimizer = CountingOptimizer(players, CONSTRAINTS)
    lineup = optimizer.get_optimal_lineup()
    assert lineup
    return {player["Name"] for player in lineup["Lineup"]}, optimizer.solves


def test_untied_slate_does_not_try_every_player() -> None:
    names, solves = _solve(candidates=1, open_slots=1)

    assert names == starter_ids() | {"U00"}
    # Best score, highest salary, and one solve showing no other lineup ties.
    assert solves == 3


def test_few_ties_cost_one_solve_each_however_many_players_there_are() -> None:
    names, solves = _solve(candidates=6, open_slots=1)

    assert names == starter_ids() | {"U00"}
    assert solves == 8


@pytest.mark.parametrize("bound", [0, 1, 3, 100])
def test_more_ties_than_the_bound_still_picks_the_lowest_ids(monkeypatch: pytest.MonkeyPatch, bound: int) -> None:
    monkeypatch.setattr(optimizer_module, "MAX_ENUMERATED_TIES", bound)

    names, _ = _solve(candidates=6, open_slots=2)

    assert names == starter_ids(2) | {"U00", "U01"}


def test_heavily_tied_slate_stops_enumerating_at_the_bound() -> None:
    # 30 tied players over 2 slots make 435 tied lineups.
    names, solves = _solve(candidates=30, open_slots=2)

    assert names == starter_ids(2) | {"U00", "U01"}
    assert solves <= 2 + optimizer_module.MAX_ENUMERATED_TIES + 30
