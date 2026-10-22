import pytest

from nba_sheet.services.lineup_notification_rendering import build_lineup_table, compact_tipoff


@pytest.mark.parametrize("value", [None, "", "invalid"])
def test_compact_tipoff_marks_unavailable_values(value: str | None) -> None:
    assert compact_tipoff(value) == "?"


def test_build_lineup_table_formats_tipoff_and_marks_invalid_values() -> None:
    lineup = [
        {
            "Name": "Player One",
            "Position": "PG",
            "Team": "LAL",
            "Salary": 5000,
            "ETR DK Points": 30.0,
            "Tipoff (ET)": "2026-03-01 19:30",
        },
        {
            "Name": "Player Two",
            "Position": "UTIL",
            "Team": "BOS",
            "Salary": 5100,
            "ETR DK Points": 28.0,
            "Tipoff (ET)": "invalid",
        },
    ]

    lines = build_lineup_table(lineup, "ETR DK Points", ["PG", "UTIL"])

    assert lines[0] == "PS  PLAYER  TM   TIP    SAL   PTS"
    assert "PG  P. One  LAL  730p  5000  30.0" in lines
    assert "UT  P. Two  BOS  ?     5100  28.0" in lines
