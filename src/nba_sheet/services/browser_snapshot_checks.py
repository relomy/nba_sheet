"""Self-check a built browser snapshot against the invariants the browser parser (web/src/snapshot.ts) enforces."""

from __future__ import annotations

import math
from typing import Any

from nba_sheet.services.implementations.optimizer import CLASSIC_SLOTS

ROSTER_SIZE = len(CLASSIC_SLOTS)
POSITIONS = frozenset({"PG", "SG", "SF", "PF", "C"})
# The browser parser's tolerances for recommendation totals.
SALARY_TOLERANCE = 0.01
POINTS_TOLERANCE = 0.05


def _nonnegative(value: Any) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(value) and value >= 0


def _player_valid(player: dict[str, Any]) -> bool:
    positions = player["positions"]
    return (
        bool(str(player["name"]).strip())
        and bool(str(player["team"]).strip())
        and bool(positions)
        and set(positions) <= POSITIONS
        and all(_nonnegative(player[field]) for field in ("salary", "projection", "minutes"))
    )


def _eligible(positions: list[str], slot: str) -> bool:
    if slot == "G":
        return bool({"PG", "SG"} & set(positions))
    if slot == "F":
        return bool({"SF", "PF"} & set(positions))
    return slot == "UTIL" or slot in positions


def _pick_failure(pick: dict[str, Any], player: dict[str, Any] | None, used_slots: set[str]) -> str | None:
    slot = pick["slot"]
    if slot not in CLASSIC_SLOTS:
        return "unknown_slot"
    if player is None:
        return "unknown_player"
    if slot in used_slots:
        return "duplicate_slot"
    if not _eligible(player["positions"], slot):
        return "slot_ineligible"
    if player["projection"] <= 0:
        return "nonpositive_projection"
    return None


def _picks_failure(picks: list[dict[str, Any]], by_id: dict[str, dict[str, Any]]) -> str | None:
    if len(picks) != ROSTER_SIZE:
        return "pick_count"
    used_slots: set[str] = set()
    used_ids: set[str] = set()
    for pick in picks:
        player = by_id.get(pick["playerId"])
        failure = _pick_failure(pick, player, used_slots)
        if failure:
            return failure
        if pick["playerId"] in used_ids:
            return "duplicate_player"
        used_slots.add(pick["slot"])
        used_ids.add(pick["playerId"])
    return None


def _totals_failure(selected: list[dict[str, Any]], recommendation: dict[str, Any], salary_cap: int) -> str | None:
    salary = sum(player["salary"] for player in selected)
    points = sum(player["projection"] for player in selected)
    if abs(recommendation["salary"] - salary) > SALARY_TOLERANCE:
        return "salary_total"
    if abs(recommendation["points"] - points) > POINTS_TOLERANCE:
        return "points_total"
    if salary > salary_cap:
        return "salary_cap"
    return None


def self_check(players: list[dict[str, Any]], recommendation: dict[str, Any], salary_cap: int) -> str | None:
    """Name of the first failed browser invariant, or None when the snapshot would import."""
    if not all(_player_valid(player) for player in players):
        return "player_invalid"
    by_id = {player["id"]: player for player in players}
    picks = recommendation["picks"]
    failure = _picks_failure(picks, by_id)
    if failure:
        return failure
    return _totals_failure([by_id[pick["playerId"]] for pick in picks], recommendation, salary_cap)
