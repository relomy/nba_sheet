"""Optimizer drift: the browser solver and the Python optimizer must pick the same lineup.

Both solve one fixed synthetic pool with a unique optimum. The objective is compared
first, then the selected player set by player ID; slot assignments are ignored because
equivalent optima may slot players differently.

The pool makes the optimum depend on every flex rule, both ways:
- narrowing: it needs a second SG-only player at G, a second PF-only player at F, and a
  C-only player at UTIL, so dropping SG from G, PF from F, or single-position players from
  UTIL changes the lineup;
- widening: "Dee Decoy" (cheap C-only) beats the G and F starters but not the UTIL one, so
  it gets in only if G or F accepts a C; "Star Splurge" gets in only if the cap is too loose.

Needs Node and `npm ci`. Marked `optimizer_drift`, which the default `uv run pytest`
deselects; run it with `uv run pytest -m optimizer_drift tests/optimizer_drift`.
"""

import json
import subprocess
from pathlib import Path

import pytest

from nba_sheet.services.implementations.optimizer import CLASSIC_SLOTS, Optimizer
from tests.optimizer_tie_helpers import starter_ids, tie_rows

pytestmark = pytest.mark.optimizer_drift

HERE = Path(__file__).parent
POOL_PATH = HERE / "pool.json"
BROWSER_RUNNER = HERE / "solve_browser.mjs"
# Smallest objective gap between the optimum and the best lineup with a different player set.
MIN_OPTIMUM_MARGIN = 1.0

# (locked player ID, excluded player ID, the optimum's player IDs)
CASES = [
    # Pat, Sam, Gil (G), Sid, Pete, Finn (F), Cole, Uma (UTIL): 289 points.
    pytest.param(None, None, {"d1", "d2", "d3", "d4", "d5", "d6", "d7", "d8"}, id="free"),
    # Locked Sol replaces Finn at F (-4) and Dee replaces excluded Uma at UTIL (-3): 282 points.
    pytest.param("d10", "d8", {"d1", "d2", "d3", "d4", "d5", "d7", "d10", "d12"}, id="lock-and-exclusion"),
]


def _tie_pool(candidates: dict[str, int], open_slots: int = 1) -> list[dict]:
    return [
        {
            "id": player_id,
            "positions": [position],
            "salary": salary,
            "projection": projection,
            "locked": False,
            "excluded": False,
        }
        for player_id, position, salary, projection in tie_rows(candidates, open_slots)
    ]


def _pool(locked: str | None, excluded: str | None) -> list[dict]:
    pool = json.loads(POOL_PATH.read_text())
    for player in pool:
        player["locked"] = player["id"] == locked
        player["excluded"] = player["id"] == excluded
    return pool


def _python_optimizer(pool: list[dict]) -> Optimizer:
    players = {
        player["id"]: {
            "DK Salary": str(player["salary"]),
            "DK Position": "/".join(player["positions"]),
            "DK Points": player["projection"],
        }
        for player in pool
    }
    return Optimizer(
        players,
        dict.fromkeys(CLASSIC_SLOTS, 1),
        ignored_players=[player["id"] for player in pool if player["excluded"]],
        required_players=[player["id"] for player in pool if player["locked"]],
    )


def _browser_solve(pool: list[dict], tmp_path: Path) -> dict:
    pool_path = tmp_path / "pool.json"
    pool_path.write_text(json.dumps(pool))
    completed = subprocess.run(
        ["node", str(BROWSER_RUNNER), str(pool_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


@pytest.mark.parametrize(("locked", "excluded", "expected_ids"), CASES)
def test_pool_has_a_unique_optimum(locked: str | None, excluded: str | None, expected_ids: set[str]) -> None:
    best, runner_up = _python_optimizer(_pool(locked, excluded)).get_top_lineups(count=2, min_lineup_diff=1)

    assert {player["Name"] for player in best["Lineup"]} == expected_ids
    assert best["Total DK Points"] - runner_up["Total DK Points"] >= MIN_OPTIMUM_MARGIN


@pytest.mark.parametrize(("locked", "excluded", "expected_ids"), CASES)
def test_browser_solver_and_python_optimizer_choose_the_same_players(
    locked: str | None, excluded: str | None, expected_ids: set[str], tmp_path: Path
) -> None:
    pool = _pool(locked, excluded)
    python_lineup = _python_optimizer(pool).get_optimal_lineup()
    assert python_lineup is not None
    browser = _browser_solve(pool, tmp_path)

    assert browser["objective"] == pytest.approx(python_lineup["Total DK Points"], abs=1e-6)
    assert sorted(browser["playerIds"]) == sorted(player["Name"] for player in python_lineup["Lineup"])


@pytest.mark.parametrize(
    ("candidates", "open_slots", "expected_candidates"),
    [
        # Salary decides: "u_b" and "u_c" outspend "u_a"; they tie, so the lowest ID wins.
        pytest.param({"u_c": 6000, "u_a": 5000, "u_b": 6000}, 1, {"u_b"}, id="salary-then-id"),
        # Two open slots: with these orders the HiGHS salary stage returns a lineup holding neither of the
        # two lowest IDs, so the ID loop adopts a new lineup twice (u_a, then u_b) before it settles.
        pytest.param({"u_c": 5000, "u_a": 5000, "u_b": 5000, "u_d": 5000}, 2, {"u_a", "u_b"}, id="id-two-steps-deep"),
        pytest.param(
            {"u_c": 5000, "u_d": 5000, "u_a": 5000, "u_b": 5000}, 2, {"u_a", "u_b"}, id="id-two-steps-deep-shuffled"
        ),
    ],
)
def test_tied_lineups_resolve_identically_in_both_solvers(
    tmp_path: Path, candidates: dict[str, int], open_slots: int, expected_candidates: set[str]
) -> None:
    """Score ties go to the highest salary, then the lowest player IDs, in both solvers."""
    pool = _tie_pool(candidates, open_slots)
    python_lineup = _python_optimizer(pool).get_optimal_lineup()
    assert python_lineup is not None
    browser = _browser_solve(pool, tmp_path)

    python_ids = sorted(player["Name"] for player in python_lineup["Lineup"])
    assert python_ids == sorted(starter_ids(open_slots) | expected_candidates)
    assert sorted(browser["playerIds"]) == python_ids
    assert browser["salary"] == python_lineup["Total Salary"]
