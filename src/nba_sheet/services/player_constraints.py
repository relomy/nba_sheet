"""Required and ignored players from the Sheet: an ignored player overrides a required one."""

from __future__ import annotations


def resolve_player_constraint_conflicts(
    required_players: list[str], ignored_players: list[str]
) -> tuple[list[str], list[str], list[str]]:
    """The required players minus the ignored ones, the ignored players, and the required players dropped.

    A required player listed twice is dropped once: the dropped list has no repeats.
    """
    ignored_set = {name for name in ignored_players if name}
    conflicts = list(dict.fromkeys(name for name in required_players if name in ignored_set))
    filtered_required = [name for name in required_players if name not in ignored_set]
    return filtered_required, ignored_players, conflicts
