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
    return [name for name in new_positions if name in old_positions and new_positions[name] != old_positions[name]]
