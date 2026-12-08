"""Tie-break slates shared by the optimizer unit tests and the optimizer-drift test.

A slate is rows of (player ID, position, salary, projection): fixed starters that hold
every slot but the open ones, SF candidates tied on projection that compete for the open
slots, and a zero-projection player with the top salary who must never be picked.
"""

CANDIDATE_PROJECTION = 23
STARTERS = (
    ("PG1", "PG", 30),
    ("SG1", "SG", 29),
    ("SF1", "SF", 28),
    ("PF1", "PF", 27),
    ("C1", "C", 26),
    ("G1", "PG", 25),
    ("F1", "PF", 24),
)
ZERO_PROJECTION_ID = "Z0"

TieRow = tuple[str, str, int, float]


def tie_rows(candidates: dict[str, int], open_slots: int = 1) -> list[TieRow]:
    """Starters for all but `open_slots` slots, plus `candidates` (ID -> salary) tied on score."""
    rows: list[TieRow] = [
        (player_id, position, 5000, projection) for player_id, position, projection in STARTERS[: 8 - open_slots]
    ]
    rows += [(player_id, "SF", salary, CANDIDATE_PROJECTION) for player_id, salary in candidates.items()]
    rows.append((ZERO_PROJECTION_ID, "SF", 9000, 0))
    return rows


def starter_ids(open_slots: int = 1) -> set[str]:
    return {player_id for player_id, _position, _projection in STARTERS[: 8 - open_slots]}
