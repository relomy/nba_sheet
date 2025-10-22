import logging

from services.lineup_comparison_handler import generate_change_summary
from services.lineup_handler import process_lineups
from services.player_deltas_service import update_and_get_player_deltas

# Configure logging for the test script
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(name)-20s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

# Mock data for testing, including a case that will produce negative deltas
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
                "Name": "Player G",
                "Position": "SG",
                "Team": "Team2",
                "Salary": 5800,
                "DK Points": 31.0,
                "Minutes": 36.0,
            },
        ],
        "Total Salary": 10800,
        "Total DK Points": 61.0,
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
            },
            {
                "Name": "Player H",
                "Position": "C",
                "Team": "Team7",
                "Salary": 6400,
                "DKFloor": 24.5,
                "Minutes": 32.0,
            },
        ],
        "Total Salary": 13400,
        "Total DKFloor": 49.5,
    },
    "DK Ceiling": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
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
                "Name": "Player G",
                "Position": "SG",
                "Team": "Team2",
                "Salary": 5800,
                "DK Points": 28.2,  # lower DK Points than old => 🔻
                "Minutes": 33.5,  # lower Minutes => 🔻
            },
        ],
        "Total Salary": 10800,
        "Total DK Points": 58.2,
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
            },
            {
                "Name": "Player H",
                "Position": "C",
                "Team": "Team7",
                "Salary": 6400,
                "DKFloor": 23.0,  # ↓
                "Minutes": 30.0,  # ↓
            },
        ],
        "Total Salary": 13400,
        "Total DKFloor": 48.0,
    },
    "DK Ceiling": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Team5",
                "Salary": 8000,
                "DK Ceiling": 50.0,  # ↑
                "Minutes": 38.0,  # ↑
            }
        ],
        "Total Salary": 8000,
        "Total DK Ceiling": 50.0,
    },
}

if __name__ == "__main__":
    logger.info("Testing lineup comparison and notification generation with deltas.")

    # Save the "old" lineup state
    process_lineups(mock_old_lineups)

    # Apply deltas to all metrics
    for metric in mock_new_lineups:
        players = mock_new_lineups[metric]["Lineup"]
        deltas = update_and_get_player_deltas(players, metric)

        for player in players:
            delta_info = deltas.get(player["Name"])
            if delta_info:
                player["delta_points"] = delta_info.points
                player["delta_minutes"] = delta_info.minutes
            else:
                player["delta_points"] = ""
                player["delta_minutes"] = ""

    # Save and compare new lineups
    changes = process_lineups(mock_new_lineups)

    if changes:
        notification = generate_change_summary(changes)
        logger.info("Generated notification: \n%s", notification)
    else:
        logger.info("No changes detected.")
        print("No changes detected.")
