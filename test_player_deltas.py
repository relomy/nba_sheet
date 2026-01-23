import logging
from typing import Any, Dict, List

from services.player_deltas_service import (
    save_etr_player_data,
    update_and_get_player_deltas,
)

# Configure logging for the test script
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s %(name)-20s %(levelname)-8s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

# Step 1: Define initial baseline players to simulate previously saved state
mock_initial_players: List[Dict[str, Any]] = [
    {
        "Name": "Player A",
        "Position": "PG",
        "Team": "Team1",
        "Salary": 5000,
        "DK Points": 30.0,
        "Minutes": 35.0,
    },
    {
        "Name": "Player B",
        "Position": "SG",
        "Team": "Team2",
        "Salary": 5500,
        "DK Points": 32.0,
        "Minutes": 36.0,
    },
    {
        "Name": "Player C",
        "Position": "SF",
        "Team": "Team3",
        "Salary": 6200,
        "DK Points": 33.0,
        "Minutes": 34.0,
    },
]

# Save the initial baseline to the JSON file
save_etr_player_data({str(p["Name"]): p for p in mock_initial_players})
logger.info("Initial player data saved for delta comparison.")

# Step 2: Define updated players with a mix of changes
mock_updated_players: List[Dict[str, Any]] = [
    {
        "Name": "Player A",  # Positive DK Points, Positive Minutes
        "Position": "PG",
        "Team": "Team1",
        "Salary": 5000,
        "DK Points": 32.5,
        "Minutes": 36.5,
    },
    {
        "Name": "Player B",  # Negative DK Points, Negative Minutes
        "Position": "SG",
        "Team": "Team2",
        "Salary": 5500,
        "DK Points": 30.5,
        "Minutes": 34.0,
    },
    {
        "Name": "Player C",  # No change in DK Points, Positive Minutes
        "Position": "SF",
        "Team": "Team3",
        "Salary": 6200,
        "DK Points": 33.0,
        "Minutes": 35.0,
    },
    {
        "Name": "Player D",  # New player
        "Position": "PF",
        "Team": "Team4",
        "Salary": 7000,
        "DK Points": 28.0,
        "Minutes": 30.0,
    },
]

# Step 3: Get deltas compared to saved baseline
metric = "DK Points"
deltas = update_and_get_player_deltas(mock_updated_players, metric)

logger.info("Updated player deltas:")
for player in mock_updated_players:
    name = str(player["Name"])
    delta_obj = deltas.get(name)

    player["delta_points"] = delta_obj.points if delta_obj else ""
    player["delta_minutes"] = delta_obj.minutes if delta_obj else ""

    logger.info(
        f"{name} — Sal: ${player['Salary']}, "
        f"Pts: {player[metric]}{player['delta_points']}, "
        f"Mins: {player['Minutes']}{player['delta_minutes']}"
    )
