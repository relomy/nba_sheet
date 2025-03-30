import logging

from services.lineup_comparison_handler import generate_change_summary
from services.lineup_handler import process_lineups

# Configure logging for the test script
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(name)-20s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

# Mock data for testing (with Minutes added)
mock_old_lineups = {
    "DK Points": {
        "Lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Team": "Team1",
                "Salary": 5000,
                "DK Points": 30.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Player C",
                "Position": "SG",
                "Team": "Team3",
                "Salary": 6000,
                "DK Points": 32.0,
                "Minutes": 36.0,
            },
        ],
        "Total Salary": 11000,
        "Total DK Points": 62.0,
    },
    "DKFloor": {
        "Lineup": [
            {
                "Name": "Player D",
                "Position": "PF",
                "Team": "Team4",
                "Salary": 7000,
                "DKFloor": 25.0,
                "Minutes": 30.0,
            }
        ],
        "Total Salary": 7000,
        "Total DKFloor": 25.0,
    },
    "DK Ceiling": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "C",
                "Team": "Team5",
                "Salary": 8000,
                "DK Ceiling": 45.0,
                "Minutes": 33.0,
            }
        ],
        "Total Salary": 8000,
        "Total DK Ceiling": 45.0,
    },
}

mock_new_lineups = {
    "DK Points": {
        "Lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Team": "Team1",
                "Salary": 5000,
                "DK Points": 30.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Player B",
                "Position": "SG",
                "Team": "Team2",
                "Salary": 5500,
                "DK Points": 28.0,
                "Minutes": 35.5,
            },
        ],
        "Total Salary": 10500,
        "Total DK Points": 58.0,
    },
    "DKFloor": {
        "Lineup": [
            {
                "Name": "Player D",
                "Position": "PF",
                "Team": "Team4",
                "Salary": 7000,
                "DKFloor": 25.0,
                "Minutes": 30.0,
            }
        ],
        "Total Salary": 7000,
        "Total DKFloor": 25.0,
    },
    "DK Ceiling": {
        "Lineup": [
            {
                "Name": "Player F",
                "Position": "SF",
                "Team": "Team6",
                "Salary": 9000,
                "DK Ceiling": 50.0,
                "Minutes": 38.0,
            }
        ],
        "Total Salary": 9000,
        "Total DK Ceiling": 50.0,
    },
}

if __name__ == "__main__":
    logger.info("Testing lineup comparison and notification generation.")

    # Save old data first
    process_lineups(mock_old_lineups)

    # Process new data and compare
    changes = process_lineups(mock_new_lineups)
    if changes:
        notification = generate_change_summary(changes)
        logger.info("Generated notification: \n%s", notification)
    else:
        logger.info("No changes detected.")
        print("No changes detected.")
