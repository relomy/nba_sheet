"""Late swap against brute force: every legal seating of generated lineups, tried one by one."""

import random
from collections.abc import Iterator
from datetime import UTC, datetime

from nba_sheet.services.late_swap import rebalance_for_late_swap

SLOTS = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
POSITIONS = ("PG", "SG", "SF", "PF", "C", "PG/SG", "SG/SF", "SF/PF", "PF/C")
LATEST_FIRST_SLOTS = ("UTIL", "G", "F")
EARLIEST_FIRST_SLOTS = ("C", "PF", "SF", "SG", "PG")
# Few distinct start times, so lineups share them; team "???" has none.
TIPOFFS = {team: datetime(2026, 1, 1, hour, tzinfo=UTC) for team, hour in (("AAA", 18), ("BBB", 19), ("CCC", 20))}
TEAMS = (*TIPOFFS, "???")


def _fits(eligible: str, slot: str) -> bool:
    own = set(eligible.split("/"))
    flex = {"G": {"PG", "SG"}, "F": {"SF", "PF"}}
    return slot == "UTIL" or slot in own or bool(own & flex.get(slot, set()))


def _seatings(players: list[dict], slots: tuple[str, ...] = SLOTS) -> Iterator[dict[str, str]]:
    """Every way of giving each slot its own eligible player, as slot -> name."""
    if not slots:
        yield {}
        return
    for index, player in enumerate(players):
        if _fits(player["Eligible"], slots[0]):
            for rest in _seatings(players[:index] + players[index + 1 :], slots[1:]):
                yield {slots[0]: player["Name"], **rest}


def _expected(players: list[dict]) -> dict[str, str]:
    """The seating with the latest starters in UTIL, then G, then F, and the earliest in C, PF, SF, SG, PG.

    A player with no start time counts as early. Among equal start times, UTIL, G and F prefer whoever fits
    fewer of G and F; remaining ties go to the lowest name.
    """

    def start(player: dict) -> float:
        return TIPOFFS[player["Team"]].timestamp() if player["Team"] in TIPOFFS else 0.0

    latest = {p["Name"]: (-start(p), _fits(p["Eligible"], "G") + _fits(p["Eligible"], "F"), p["Name"]) for p in players}
    earliest = {p["Name"]: (start(p), p["Name"]) for p in players}
    best = min(
        _seatings(players),
        key=lambda seating: (
            [latest[seating[slot]] for slot in LATEST_FIRST_SLOTS]
            + [earliest[seating[slot]] for slot in EARLIEST_FIRST_SLOTS]
        ),
    )
    return {name: slot for slot, name in best.items()}


def _lineups(count: int) -> Iterator[tuple[random.Random, list[dict], list[dict[str, str]]]]:
    """Random lineups that can be seated, with their legal seatings."""
    rng = random.Random(0)
    while count:
        players = [
            {"Name": f"p{index}", "Team": rng.choice(TEAMS), "Eligible": rng.choice(POSITIONS)} for index in range(8)
        ]
        seatings = list(_seatings(players))
        if seatings:
            count -= 1
            yield rng, players, seatings


def _seated(players: list[dict], seating: dict[str, str]) -> list[dict]:
    slot_of = {name: slot for slot, name in seating.items()}
    return [dict(player, Position=slot_of[player["Name"]]) for player in players]


def test_seating_matches_brute_force_whatever_slots_and_order_came_in() -> None:
    for rng, players, seatings in _lineups(60):
        expected = _expected(players)
        for seating in rng.sample(seatings, min(3, len(seatings))):
            lineup = _seated(players, seating)
            rng.shuffle(lineup)

            result = rebalance_for_late_swap(lineup, TIPOFFS, log_mode="quiet")

            assert {p["Name"]: p["Position"] for p in result} == expected, lineup
            assert [p["Name"] for p in result] == [p["Name"] for p in lineup]
