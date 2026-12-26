"""A small saved sample of the nflverse schedule CSV (made-up dates in the 2026 season), for tests that must not use the network."""

HEADER = "game_id,season,game_type,week,gameday,weekday,gametime,away_team,home_team"
LINES = [
    "2026_17_SEA_LA,2026,REG,17,2026-12-27,Sunday,16:25,SEA,LA",
    "2026_17_NE_JAX,2026,REG,17,2026-12-27,Sunday,13:00,NE,JAX",
    "2026_17_DEN_KC,2026,REG,17,2026-12-28,Monday,20:15,DEN,KC",
    "2026_18_SEA_LA,2026,REG,18,2027-01-03,Sunday,13:00,SEA,LA",
    "2026_18_NE_JAX,2026,REG,18,2027-01-03,Sunday,13:00,NE,JAX",
    "2026_18_DEN_KC,2026,REG,18,2027-01-03,Sunday,13:00,DEN,KC",
]


def schedule_csv(*lines: str) -> str:
    return "\n".join([HEADER, *(lines or LINES)]) + "\n"


DECIDED_WEEK_18 = [*LINES[:3], "2026_18_SEA_LA,2026,REG,18,2027-01-03,Sunday,16:25,SEA,LA", *LINES[4:]]
