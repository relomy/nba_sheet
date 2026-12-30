"""Roster-slot rules: which slots a player fits, and picking players who can fill them all.

The optimizer picks players, not (player, slot) pairs: a slot per pair makes every way of
seating one lineup a separate solution, which the solver has to work through one by one.
`slot_limits` is what makes picking players enough, and `assign_slots` seats them afterwards.
"""


def eligible_slots(dk_position: str) -> frozenset[str]:
    """The DraftKings Classic slots a player with this DK position may fill."""
    own = set(dk_position.split("/"))
    slots = own | {"UTIL"}
    if own & {"PG", "SG"}:
        slots.add("G")
    if own & {"SF", "PF"}:
        slots.add("F")
    return frozenset(slots)


def slot_limits(eligible: dict[str, frozenset[str]], counts: dict[str, int]) -> list[tuple[list[str], int]]:
    """(players, most of them a lineup may hold) rows under which any full lineup can be seated.

    By Hall's theorem, a full set of players can each take their own slot when, for every set of
    slots, the players who fit nowhere else number no more than those slots. Only unions of
    players' eligible slots need a row.
    """
    unions: set[frozenset[str]] = {frozenset()}
    for kind in set(eligible.values()):
        unions |= {union | kind for union in unions}
    rows = []
    for union in sorted(unions, key=sorted):
        size = sum(counts.get(slot, 0) for slot in union)
        members = [player for player, slots in eligible.items() if slots <= union]
        if len(members) > size:
            rows.append((members, size))
    return rows


def assign_slots(eligible: dict[str, frozenset[str]], counts: dict[str, int]) -> dict[str, str]:
    """Each player's slot, seating them in order and moving earlier ones along when needed."""
    slots = [slot for slot, count in counts.items() for _ in range(count)]
    holders: dict[int, str] = {}

    def seat(player: str, tried: set[int]) -> bool:
        for index, slot in enumerate(slots):
            if slot in eligible[player] and index not in tried:
                tried.add(index)
                if index not in holders or seat(holders[index], tried):
                    holders[index] = player
                    return True
        return False

    for player in eligible:
        seat(player, set())
    return {player: slots[index] for index, player in holders.items()}
