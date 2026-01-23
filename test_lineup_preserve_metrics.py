import json
import os

from services import lineup_handler
from services.lineup_handler import process_lineups

TEST_LINEUP_PATH = "test_optimized_lineups_preserve.json"


def _cleanup_test_file() -> None:
    if os.path.exists(TEST_LINEUP_PATH):
        os.remove(TEST_LINEUP_PATH)


if __name__ == "__main__":
    _cleanup_test_file()
    lineup_handler.LINEUP_FILE = TEST_LINEUP_PATH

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

    with open(TEST_LINEUP_PATH, "r", encoding="utf-8") as file:
        saved = json.load(file)

    assert "Averaged DK Points" in saved, "Averaged DK Points should be preserved."

    _cleanup_test_file()
    print("OK: Averaged DK Points preserved when missing from new lineups.")
