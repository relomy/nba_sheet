from __future__ import annotations

import logging

from nba_sheet.services.types import LineupChange, LineupEntry, LineupResult, OptimalLineups, StoredLineups

logger = logging.getLogger(__name__)

REBUILD_MIN_SWAPS = 4
"""An Opto change with at least this many Swaps (more than 3) is a Rebuild."""


def build_position_maps(
    old_lineup: list[LineupEntry], new_lineup: list[LineupEntry]
) -> tuple[dict[str, str], dict[str, str]]:
    old_positions: dict[str, str] = {}
    for player in old_lineup:
        name = player.get("Name")
        position = player.get("Position")
        if isinstance(name, str) and isinstance(position, str):
            old_positions[name] = position

    new_positions: dict[str, str] = {}
    for player in new_lineup:
        name = player.get("Name")
        position = player.get("Position")
        if isinstance(name, str) and isinstance(position, str):
            new_positions[name] = position

    return old_positions, new_positions


def moved_names(old_positions: dict[str, str], new_positions: dict[str, str]) -> list[str]:
    return [name for name in new_positions if name in old_positions and new_positions[name] != old_positions[name]]


def compare_lineups(old_lineups: StoredLineups, new_lineups: OptimalLineups) -> list[LineupChange]:
    """
    Compare old and new lineups and detect changes.

    Args:
        old_lineups (Dict[str, dict]): Previously stored lineups.
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of changes for each metric.
    """
    changes: list[LineupChange] = []
    for metric, new_lineup in new_lineups.items():
        old_lineup = old_lineups.get(metric, {})

        # Extract lineup lists
        old_lineup_players = old_lineup.get("Lineup", [])
        new_lineup_players = new_lineup.get("Lineup", [])

        # Convert to dictionaries for easy lookup
        old_players_dict = {p["Name"]: p for p in old_lineup_players}
        new_players_dict = {p["Name"]: p for p in new_lineup_players}

        # Determine added and removed players
        added = [new_players_dict[name] for name in new_players_dict if name not in old_players_dict]
        removed = [old_players_dict[name] for name in old_players_dict if name not in new_players_dict]

        if added or removed:
            changes.append(
                {
                    "metric": metric,
                    "added": added,
                    "removed": removed,
                    "new_lineup": new_lineup_players,
                    "old_lineup": old_lineup_players,
                }
            )
            logger.info("Lineup changed for '%s'.", metric)
            logger.debug("Added: %s", added)
            logger.debug("Removed: %s", removed)

    return changes


def _to_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def _metric_total(lineup: LineupResult | None, metric: str) -> float:
    if not lineup:
        return 0.0
    total_key = f"Total {metric}"
    if total_key in lineup:
        return _to_float(lineup.get(total_key))
    players = lineup.get("Lineup", [])
    total = 0.0
    for player in players:
        total += _to_float(player.get(metric))
    return total


def _player_identity(player: LineupEntry) -> str | None:
    name = player.get("Name")
    if name is None:
        return None
    return f"Name:{name}"


def _normalize_salary(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, (int, float, str)):
        return None
    try:
        salary = float(value)
    except (TypeError, ValueError):
        return None
    if salary.is_integer():
        return float(int(salary))
    return salary


def canonical_lineup_key(
    lineup: list[LineupEntry],
) -> tuple[tuple[str, float], ...] | None:
    if not lineup:
        return None
    normalized: list[tuple[str, float]] = []
    for player in lineup:
        player_key = _player_identity(player)
        if player_key is None:
            return None
        salary = _normalize_salary(player.get("Salary"))
        if salary is None:
            return None
        normalized.append((player_key, salary))
    return tuple(sorted(normalized))


def lineups_effectively_same(a: list[LineupEntry], b: list[LineupEntry]) -> bool:
    key_a = canonical_lineup_key(a)
    key_b = canonical_lineup_key(b)
    if key_a is None or key_b is None:
        return False
    return key_a == key_b


def lineups_have_same_players(a: list[LineupEntry], b: list[LineupEntry]) -> bool:
    names_a = {name for player in a if (name := player.get("Name"))}
    names_b = {name for player in b if (name := player.get("Name"))}
    return names_a == names_b
