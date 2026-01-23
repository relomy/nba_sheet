import logging
from typing import Any, Dict

from services import lineup_handler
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

# Test-specific file overrides
lineup_handler.LINEUP_FILE = "test_optimized_lineups.json"

LineupEntry = Dict[str, Any]
LineupResult = Dict[str, Any]
OptimalLineups = Dict[str, LineupResult]

# Mock data for testing, including a case that will produce negative deltas
mock_old_lineups: OptimalLineups = {
    "ETR DK Points": {
        "Lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Team": "Team1",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Player G",
                "Position": "SG",
                "Team": "Team2",
                "Salary": 5800,
                "ETR DK Points": 31.0,
                "Minutes": 36.0,
            },
        ],
        "Total Salary": 10800,
        "Total ETR DK Points": 61.0,
    },
    "FL DK Points": {
        "Lineup": [
            {
                "Name": "Player D",
                "Position": "PF",
                "Team": "Team4",
                "Salary": 7000,
                "FL DK Points": 25.0,
                "Minutes": 30.0,
            },
            {
                "Name": "Player H",
                "Position": "C",
                "Team": "Team7",
                "Salary": 6400,
                "FL DK Points": 24.5,
                "Minutes": 32.0,
            },
        ],
        "Total Salary": 13400,
        "Total FL DK Points": 49.5,
    },
    "Averaged DK Points": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Team5",
                "Salary": 8000,
                "Averaged DK Points": 45.0,
                "Minutes": 33.0,
            }
        ],
        "Total Salary": 8000,
        "Total Averaged DK Points": 45.0,
    },
}

mock_new_lineups: OptimalLineups = {
    "ETR DK Points": {
        "Lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Team": "Team1",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Player G",
                "Position": "SG",
                "Team": "Team2",
                "Salary": 5800,
                "ETR DK Points": 28.2,  # lower DK Points than old => 🔻
                "Minutes": 33.5,  # lower Minutes => 🔻
            },
        ],
        "Total Salary": 10800,
        "Total ETR DK Points": 58.2,
    },
    "FL DK Points": {
        "Lineup": [
            {
                "Name": "Player D",
                "Position": "PF",
                "Team": "Team4",
                "Salary": 7000,
                "FL DK Points": 25.0,
                "Minutes": 30.0,
            },
            {
                "Name": "Player H",
                "Position": "C",
                "Team": "Team7",
                "Salary": 6400,
                "FL DK Points": 23.0,  # ↓
                "Minutes": 30.0,  # ↓
            },
        ],
        "Total Salary": 13400,
        "Total FL DK Points": 48.0,
    },
    "Averaged DK Points": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Team5",
                "Salary": 8000,
                "Averaged DK Points": 50.0,  # ↑
                "Minutes": 38.0,  # ↑
            }
        ],
        "Total Salary": 8000,
        "Total Averaged DK Points": 50.0,
    },
}

if __name__ == "__main__":
    logger.info("Testing lineup comparison and notification generation with deltas.")

    # Save the "old" lineup state
    process_lineups(mock_old_lineups)

    # Apply deltas to all metrics
    delta_metric_map = {
        "ETR DK Points": "DK Points",
        "FL DK Points": "DK Points",
        "Averaged DK Points": "DK Points",
    }
    for metric in mock_new_lineups:
        players = mock_new_lineups[metric]["Lineup"]
        delta_metric = delta_metric_map[metric]
        deltas = update_and_get_player_deltas(players, delta_metric)

        for player in players:
            delta_info = deltas.get(player["Name"])
            if delta_info:
                player["delta_points"] = delta_info.points
                player["delta_minutes"] = delta_info.minutes
            else:
                player["delta_points"] = ""
                player["delta_minutes"] = ""
            # Rename the points key
            if delta_metric in player:
                player[metric] = player.pop(delta_metric)
        # Rename the total key
        if "Total " + delta_metric in mock_new_lineups[metric]:
            mock_new_lineups[metric]["Total " + metric] = mock_new_lineups[metric].pop(
                "Total " + delta_metric
            )

    # Save and compare new lineups
    changes = process_lineups(mock_new_lineups)

    if changes:
        notification = generate_change_summary(changes)
        logger.info("Generated notification: \n%s", notification)
    else:
        logger.info("No changes detected.")
