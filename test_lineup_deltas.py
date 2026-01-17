import json
import logging
from typing import Any

import services.lineup_handler as lineup_handler
import services.player_deltas_service as deltas_service
from services.lineup_comparison_handler import generate_change_summary
from services.lineup_handler import process_lineups
from services.player_deltas_service import (
    PlayerDeltas,
    save_projection_data,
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

# Step 1: Save test projection data
deltas_service.METRIC_CACHE_FILES.update(
    {
        "ETR DK Points": "test_etr_player_data.json",
        "FL DK Points": "test_flabs_player_data.json",
        "Averaged DK Points": "test_averaged_player_data.json",
    }
)

mock_etr_data = {
    "Player A": {"DK Points": 30.0, "Minutes": 34.0},
    "Player G": {"DK Points": 31.0, "Minutes": 36.0},
    "Player D": {"DK Points": 25.0, "Minutes": 30.0},
    "Player H": {"DK Points": 24.5, "Minutes": 32.0},
    "Player E": {"DK Points": 45.0, "Minutes": 33.0},
}
mock_flabs_data = {
    "Player C": {"DK Points": 25.0, "Minutes": 30.0},
    "Player H": {"DK Points": 24.5, "Minutes": 32.0},
}
mock_avg_data = {
    "Player E": {"Avg DK Points": 45.0, "Minutes": 33.0},
}
save_projection_data("ETR DK Points", mock_etr_data)
save_projection_data("FL DK Points", mock_flabs_data)
save_projection_data("Averaged DK Points", mock_avg_data)

# Step 2: Save previous lineups
mock_old_lineups = {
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
with open(test_lineup_path, "w") as f:
    json.dump(mock_old_lineups, f, indent=4)

# Step 3: New lineups (with changes)
mock_new_lineups: dict[str, dict[str, Any]] = {
    "ETR DK Points": {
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
    "FL DK Points": {
        "Lineup": [
            {
                "Name": "Player C",
                "Position": "PF",
                "Team": "Team3",
                "Salary": 6800,
                "DK Points": 25.0,
                "Minutes": 30.0,
            }
        ],
        "Total Salary": 6800,
        "Total DK Points": 25.0,
    },
    "Averaged DK Points": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Team5",
                "Salary": 8000,
                "DK Points": 50.0,
                "Minutes": 38.0,
            }
        ],
        "Total Salary": 8000,
        "Total DK Points": 50.0,
    },
}

# Step 4: Inject deltas using new service
delta_metric_map = {
    "ETR DK Points": "ETR DK Points",
    "FL DK Points": "FL DK Points",
    "Averaged DK Points": "Averaged DK Points",
}
for metric, lineup_data in mock_new_lineups.items():
    delta_metric = delta_metric_map[metric]
    deltas = update_and_get_player_deltas(lineup_data["Lineup"], delta_metric)
    for player in lineup_data["Lineup"]:
        delta = deltas.get(player["Name"], PlayerDeltas())
        player["delta_points"] = delta.points
        player["delta_minutes"] = delta.minutes
        # Rename the points key to match the metric
        if "DK Points" in player:
            player[metric] = player.pop("DK Points")
    # Rename the total key
    if "Total " + delta_metric in lineup_data:
        lineup_data["Total " + metric] = lineup_data.pop("Total " + delta_metric)

# Step 5: Detect changes
logger.info("🔍 Testing lineup changes with deltas...")
changes = process_lineups(mock_new_lineups)

# Step 6: Display notification
if changes:
    message = generate_change_summary(changes)
    logger.info("📝 Notification:\n%s", message)
else:
    logger.info("✅ No changes detected.")
