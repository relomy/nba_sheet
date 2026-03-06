from __future__ import annotations

from nba_sheet.services.types import LineupEntry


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
