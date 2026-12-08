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


def _tie_pool() -> list[dict]:
    """Seven fixed starters plus three SF candidates tied on score for the last slot.

    "u_a" has the lowest salary; "u_b" and "u_c" tie on score and salary, so the player ID decides.
    """
    starters = [("PG", 30), ("SG", 29), ("SF", 28), ("PF", 27), ("C", 26), ("PG", 25), ("PF", 24)]
    pool = [
        {"id": f"s{index}", "positions": [position], "salary": 5000, "projection": projection}
        for index, (position, projection) in enumerate(starters)
    ]
    pool += [
        {"id": player_id, "positions": ["SF"], "salary": salary, "projection": 23}
        for player_id, salary in (("u_c", 6000), ("u_a", 5000), ("u_b", 6000))
    ]
    for player in pool:
        player["locked"] = player["excluded"] = False
    return pool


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


def test_tied_lineups_resolve_identically_in_both_solvers(tmp_path: Path) -> None:
    """Score ties go to the highest salary, then the lowest player ID, in both solvers."""
    pool = _tie_pool()
    python_lineup = _python_optimizer(pool).get_optimal_lineup()
    assert python_lineup is not None
    browser = _browser_solve(pool, tmp_path)

    python_ids = sorted(player["Name"] for player in python_lineup["Lineup"])
    assert python_ids == sorted([*(f"s{index}" for index in range(7)), "u_b"])
    assert sorted(browser["playerIds"]) == python_ids
    assert browser["salary"] == python_lineup["Total Salary"]
