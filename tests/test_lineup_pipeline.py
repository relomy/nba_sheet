import logging
from datetime import datetime, timezone

from nba_sheet.services.lineup_pipeline import _finalize_lineup_for_output
from nba_sheet.services.types import LineupResult


def test_finalize_lineup_for_output_does_not_mutate_input() -> None:
    lineup_result: LineupResult = {
        "Lineup": [
            {
                "Name": "Player A",
                "Team": "AAA",
                "Position": "PG",
                "DK Points": 31.5,
            }
        ],
        "Total DK Points": 31.5,
    }
    original: LineupResult = {
        "Lineup": [
            {
                "Name": "Player A",
                "Team": "AAA",
                "Position": "PG",
                "DK Points": 31.5,
            }
        ],
        "Total DK Points": 31.5,
    }

    result = _finalize_lineup_for_output(
        "ETR DK Points",
        lineup_result,
        "DK Points",
        {"Player A": {"YPosition": "PG"}},
        {"AAA": datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)},
        {"AAA": "AAA@BBB"},
        logging.getLogger(__name__),
    )

    assert lineup_result == original
    assert result is not lineup_result
    assert result is not None
    assert result["Lineup"][0]["Game"] == "AAA@BBB"
    assert result["Lineup"][0]["Tipoff (ET)"] == "2025-12-31 19:00"
    assert result["Lineup"][0]["ETR DK Points"] == 31.5
