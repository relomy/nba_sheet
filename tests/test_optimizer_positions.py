"""The roster-slot rules behind the optimizer: its player limits and its seating."""

import random

from nba_sheet.services.implementations.optimizer_positions import assign_slots, eligible_slots, slot_limits

CLASSIC = dict.fromkeys(("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"), 1)
POSITIONS = ("PG", "SG", "SF", "PF", "C", "PG/SG", "SG/SF", "SF/PF", "PF/C")


def test_seating_moves_an_earlier_player_to_make_room() -> None:
    eligible = {"Both": eligible_slots("PG/SG"), "PG only": eligible_slots("PG")}

    assert assign_slots(eligible, {"PG": 1, "SG": 1}) == {"Both": "SG", "PG only": "PG"}


def _can_be_seated(eligible: list[frozenset[str]]) -> bool:
    """Whether every player can take their own slot, by trying every way of seating them."""
    taken: set[frozenset[str]] = {frozenset()}
    for slots in eligible:
        taken = {used | {slot} for used in taken for slot in slots if slot not in used}
    return bool(taken)


def test_slot_limits_allow_exactly_the_eights_that_can_be_seated() -> None:
    rng = random.Random(0)
    seatable = 0
    for _ in range(400):
        eligible = {f"p{index}": eligible_slots(rng.choice(POSITIONS)) for index in range(len(CLASSIC))}

        within_limits = all(len(players) <= limit for players, limit in slot_limits(eligible, CLASSIC))

        assert within_limits == _can_be_seated(list(eligible.values())), eligible
        if within_limits:
            seatable += 1
            seating = assign_slots(eligible, CLASSIC)
            assert sorted(seating.values()) == sorted(CLASSIC)
            assert all(slot in eligible[player] for player, slot in seating.items())
    # The sample holds plenty of both answers.
    assert 50 < seatable < 350
