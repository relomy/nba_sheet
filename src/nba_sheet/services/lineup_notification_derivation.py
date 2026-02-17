from __future__ import annotations

from nba_sheet.services.types import LineupEntry

POSITION_ORDER = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]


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
    return [
        name
        for name in new_positions
        if name in old_positions and new_positions[name] != old_positions[name]
    ]


def filter_moved_players(
    added: list[LineupEntry], removed: list[LineupEntry], move_names: list[str]
) -> tuple[list[LineupEntry], list[LineupEntry]]:
    move_names_set = set(move_names)
    if not move_names_set:
        return added, removed
    filtered_added = [p for p in added if p.get("Name") not in move_names_set]
    filtered_removed = [p for p in removed if p.get("Name") not in move_names_set]
    return filtered_added, filtered_removed


def group_changes_by_position(
    added: list[LineupEntry], removed: list[LineupEntry]
) -> dict[str, dict[str, list[LineupEntry]]]:
    grouped_changes: dict[str, dict[str, list[LineupEntry]]] = {}
    for player in added:
        position = str(player.get("Position", ""))
        grouped_changes.setdefault(position, {"added": [], "removed": []})
        grouped_changes[position]["added"].append(player)
    for player in removed:
        position = str(player.get("Position", ""))
        grouped_changes.setdefault(position, {"added": [], "removed": []})
        grouped_changes[position]["removed"].append(player)
    return grouped_changes
