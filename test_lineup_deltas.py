import json
import logging

import services.lineup_handler as lineup_handler
from services.lineup_comparison_handler import generate_change_summary
from services.lineup_handler import process_lineups
from services.player_deltas_service import (
    PlayerDeltas,
    save_etr_player_data,
    update_and_get_player_deltas,
)

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(name)-20s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Test-specific file overrides
test_etr_path = "test_etr_player_data.json"
test_lineup_path = "test_optimized_lineups.json"
lineup_handler.LINEUP_FILE = test_lineup_path

# Step 1: Save test ETR data
mock_etr_data = {
    "Player A": {"DK Points": 30.0, "Minutes": 34.0},
    "Player G": {"DK Points": 31.0, "Minutes": 36.0},
    "Player D": {"DKFloor": 25.0, "Minutes": 30.0},
    "Player H": {"DKFloor": 24.5, "Minutes": 32.0},
    "Player E": {"DK Ceiling": 45.0, "Minutes": 33.0},
}
save_etr_player_data(mock_etr_data)

# Step 2: Save previous lineups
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
with open(test_lineup_path, "w") as f:
    json.dump(mock_old_lineups, f, indent=4)

# Step 3: New lineups (with changes)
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
                "Salary": 6000,
                "DK Points": 29.5,
                "Minutes": 32.0,
            },
        ],
        "Total Salary": 11000,
        "Total DK Points": 59.5,
    },
    "DKFloor": {
        "Lineup": [
            {
                "Name": "Player C",
                "Position": "PF",
                "Team": "Team3",
                "Salary": 6800,
                "DKFloor": 25.0,
                "Minutes": 30.0,
            }
        ],
        "Total Salary": 6800,
        "Total DKFloor": 25.0,
    },
    "DK Ceiling": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Team5",
                "Salary": 8000,
                "DK Ceiling": 50.0,
                "Minutes": 38.0,
            }
        ],
        "Total Salary": 8000,
        "Total DK Ceiling": 50.0,
    },
}

# Step 4: Inject deltas using new service
for metric, lineup_data in mock_new_lineups.items():
    deltas = update_and_get_player_deltas(lineup_data["Lineup"], metric)
    for player in lineup_data["Lineup"]:
        delta = deltas.get(player["Name"], PlayerDeltas())
        player["delta_points"] = delta.points
        player["delta_minutes"] = delta.minutes

# Step 5: Detect changes
logger.info("🔍 Testing lineup changes with deltas...")
changes = process_lineups(mock_new_lineups)

# Step 6: Display notification
if changes:
    message = generate_change_summary(changes)
    logger.info("📝 Notification:\n%s", message)
else:
    logger.info("✅ No changes detected.")
