import json

from nba_sheet.services.lineup_handler import process_lineups


def test_preserves_missing_metric(temp_lineup_file) -> None:
    old_lineups = {
        "ETR DK Points": {
            "Lineup": [{"Name": "Player A", "Position": "PG", "Salary": 5000}],
            "Total Salary": 5000,
        },
        "Averaged DK Points": {
            "Lineup": [{"Name": "Player B", "Position": "SG", "Salary": 6000}],
            "Total Salary": 6000,
        },
    }

    new_lineups_missing_avg = {
        "ETR DK Points": {
            "Lineup": [{"Name": "Player A", "Position": "PG", "Salary": 5000}],
            "Total Salary": 5000,
        }
    }

    process_lineups(old_lineups)
    process_lineups(new_lineups_missing_avg)

    with open(temp_lineup_file, "r", encoding="utf-8") as file:
        saved = json.load(file)

    assert "Averaged DK Points" in saved
