"""Optimizer drift: the browser solver and the Python optimizer must pick the same lineup.

Both solve one fixed synthetic pool with a unique optimum. The objective is compared
first, then the selected player set by player ID; slot assignments are ignored because
equivalent optima may slot players differently.

Needs Node and `npm ci`. This directory is outside pytest's `testpaths`, so the default
`uv run pytest` never collects it. Run it with `uv run pytest optimizer_drift`.
"""

import json
import subprocess
from pathlib import Path

import pytest

from nba_sheet.services.implementations.optimizer import Optimizer

HERE = Path(__file__).parent
POOL_PATH = HERE / "pool.json"
BROWSER_RUNNER = HERE / "solve_browser.mjs"
CLASSIC_SLOTS = dict.fromkeys(["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"], 1)
# Smallest objective gap between the optimum and the best lineup with a different player set.
MIN_OPTIMUM_MARGIN = 1.0


def _python_optimizer() -> Optimizer:
    pool = json.loads(POOL_PATH.read_text())
    players = {
        player["id"]: {
            "DK Salary": str(player["salary"]),
            "DK Position": "/".join(player["positions"]),
            "DK Points": player["projection"],
        }
        for player in pool
    }
    return Optimizer(players, CLASSIC_SLOTS)


def _browser_solve() -> dict:
    completed = subprocess.run(
        ["node", str(BROWSER_RUNNER), str(POOL_PATH)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_pool_has_a_unique_optimum() -> None:
    best, runner_up = _python_optimizer().get_top_lineups(count=2, min_lineup_diff=1)

    assert best["Total DK Points"] - runner_up["Total DK Points"] >= MIN_OPTIMUM_MARGIN


def test_browser_solver_and_python_optimizer_choose_the_same_players() -> None:
    python_lineup = _python_optimizer().get_optimal_lineup()
    browser = _browser_solve()

    assert browser["objective"] == pytest.approx(python_lineup["Total DK Points"], abs=1e-6)
    assert sorted(browser["playerIds"]) == sorted(player["Name"] for player in python_lineup["Lineup"])
