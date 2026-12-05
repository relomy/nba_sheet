"""Opto comparison: a new Opto against a baseline Opto, in the glossary's terms.

``compare_optos`` gives the Swaps, the Moves, whether the change is a Rebuild, and both Opto totals. The
send decision and every lineup notification renderer read those answers from here instead of re-deriving
them. The caller chooses the baseline Opto: the send decision and the rendered message pass different ones.

Three "same lineup" tests live here too. They are deliberately distinct and are not interchangeable:
``same_player_names`` (the send decision's "players changed"), ``same_players_and_salaries`` (an Averaged
Opto matching ETR's) and ``OptoComparison.has_swaps`` (the comparison found a Swap).
"""

from __future__ import annotations

from dataclasses import dataclass

from nba_sheet.services.types import LineupEntry, LineupResult

REBUILD_MORE_THAN_SWAPS = 3
"""A Rebuild is an Opto change with more than 3 Swaps."""


@dataclass(frozen=True)
class Move:
    """A player in both Optos whose roster slot changed. Not a Swap."""

    name: str
    from_slot: str
    """The player's roster slot in the baseline Opto."""
    to_slot: str
    """The player's roster slot in the new Opto."""


@dataclass(frozen=True)
class OptoComparison:
    """A new Opto against a baseline Opto; build it with ``compare_optos``."""

    has_baseline: bool
    """Whether there is a baseline Opto with players; one with no players still gives a ``baseline_total``."""
    new_players: list[LineupEntry]
    swaps_in: list[LineupEntry]
    """Players in the new Opto but not the baseline Opto, in new Opto order."""
    swaps_out: list[LineupEntry]
    """Players in the baseline Opto but not the new Opto, in baseline Opto order."""
    moves: list[Move]
    """The Moves, in new Opto order."""
    total: float
    """The new Opto's total (``opto_total``)."""
    baseline_total: float | None
    """The baseline Opto's total; ``None`` when there is no baseline Opto."""

    @property
    def total_change(self) -> float | None:
        """The new total minus the baseline total; ``None`` when there is no baseline Opto."""
        return None if self.baseline_total is None else self.total - self.baseline_total

    @property
    def is_rebuild(self) -> bool:
        """An Opto change with more than 3 Swaps."""
        return len(self.swaps_in) > REBUILD_MORE_THAN_SWAPS

    @property
    def has_swaps(self) -> bool:
        """Whether any player entered or left the Opto; a Move alone is not a Swap."""
        return bool(self.swaps_in or self.swaps_out)


def compare_optos(metric: str, baseline: LineupResult | None, new: LineupResult) -> OptoComparison:
    """Compare the new Opto with the caller's baseline Opto.

    No baseline means ``None`` or an empty dict. A baseline with no players, such as ``{"Lineup": []}``
    with a ``Total {metric}``, is still a baseline: it yields a ``baseline_total`` and a ``total_change``.
    Players are matched by name, so a player who only changed roster slot is a Move, not a Swap.
    """
    old_players = baseline.get("Lineup", []) if baseline else []
    new_players = new.get("Lineup", [])
    old_by_name = {player["Name"]: player for player in old_players}
    new_by_name = {player["Name"]: player for player in new_players}
    return OptoComparison(
        has_baseline=bool(old_players),
        new_players=new_players,
        swaps_in=[player for name, player in new_by_name.items() if name not in old_by_name],
        swaps_out=[player for name, player in old_by_name.items() if name not in new_by_name],
        moves=_moves(old_players, new_players),
        total=opto_total(new, metric),
        baseline_total=opto_total(baseline, metric) if baseline else None,
    )


def _slots(players: list[LineupEntry]) -> dict[str, str]:
    """Each player's roster slot by name, skipping an entry without a string name and slot."""
    slots: dict[str, str] = {}
    for player in players:
        name, position = player.get("Name"), player.get("Position")
        if isinstance(name, str) and isinstance(position, str):
            slots[name] = position
    return slots


def _moves(old_players: list[LineupEntry], new_players: list[LineupEntry]) -> list[Move]:
    """The players in both Optos whose roster slot changed, in new Opto order."""
    old_slots, new_slots = _slots(old_players), _slots(new_players)
    return [
        Move(name, old_slots[name], slot)
        for name, slot in new_slots.items()
        if name in old_slots and slot != old_slots[name]
    ]


def _to_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def opto_total(opto: LineupResult, metric: str) -> float:
    """The Opto's ``Total {metric}``; only an Opto without that key sums its players' values.

    Stored values are coerced to numbers, and one that can't be is 0.
    """
    total_key = f"Total {metric}"
    if total_key in opto:
        return _to_float(opto.get(total_key))
    total = 0.0
    for player in opto.get("Lineup", []):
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


def same_players_and_salaries(a: list[LineupEntry], b: list[LineupEntry]) -> bool:
    """Whether two Optos hold the same players at the same salaries, slots ignored.

    An empty Opto, or any player without a name or salary, is never the same. An Averaged Opto that
    passes this matches ETR's.
    """
    key_a = canonical_lineup_key(a)
    key_b = canonical_lineup_key(b)
    if key_a is None or key_b is None:
        return False
    return key_a == key_b


def same_player_names(a: list[LineupEntry], b: list[LineupEntry]) -> bool:
    """Whether two Optos hold the same set of non-empty player names, slots ignored.

    The send decision's "players changed" test.
    """
    names_a = {name for player in a if (name := player.get("Name"))}
    names_b = {name for player in b if (name := player.get("Name"))}
    return names_a == names_b
