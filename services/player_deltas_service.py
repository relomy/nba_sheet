import json
import os
from dataclasses import dataclass
from typing import Dict, List

ETR_PLAYER_DATA_FILE = "etr_player_data.json"


@dataclass
class PlayerDeltas:
    points: str = ""
    minutes: str = ""


def save_etr_player_data(data_dict: Dict[str, Dict]) -> None:
    """Save the full ETR player dictionary to a JSON file."""
    with open(ETR_PLAYER_DATA_FILE, "w", encoding="utf-8") as file:
        json.dump(data_dict, file, indent=4)


def load_etr_player_data() -> Dict[str, Dict]:
    """Load the full ETR player dictionary from a JSON file."""
    if not os.path.exists(ETR_PLAYER_DATA_FILE):
        return {}
    with open(ETR_PLAYER_DATA_FILE, "r", encoding="utf-8") as file:
        return json.load(file)


def compute_delta(current_value: float, previous_value: float, is_minutes=False) -> str:
    """Compute delta string with sign, color, and emoji."""
    delta = round(current_value - previous_value, 1)
    if delta == 0:
        return ""
    if abs(delta) == round(current_value, 1):
        return ""
    emoji = "🟢" if delta > 0 else "🔻"
    sign = "+" if delta > 0 else ""
    label = "Min" if is_minutes else "Pts"
    return f" ({emoji} {sign}{delta:.1f} {label})"


def update_and_get_player_deltas(
    current_players: List[Dict], metric: str
) -> Dict[str, PlayerDeltas]:
    """
    Compare current players to previously saved ETR data and compute deltas.

    Args:
        current_players (List[Dict]): Current list of players with metric and Minutes
        metric (str): The scoring metric, e.g. "DK Points"

    Returns:
        Dict[str, PlayerDeltas]: Mapping of player name to deltas for points and minutes.
    """
    previous_data = load_etr_player_data()
    delta_info: Dict[str, PlayerDeltas] = {}

    for player in current_players:
        name = player.get("Name")
        curr_pts = float(player.get(metric, 0))
        curr_min = float(player.get("Minutes", 0))

        prev_entry = previous_data.get(name, {})
        prev_pts = float(prev_entry.get(metric, 0))
        prev_min = float(prev_entry.get("Minutes", 0))

        delta_info[name] = PlayerDeltas(
            points=compute_delta(curr_pts, prev_pts),
            minutes=compute_delta(curr_min, prev_min, is_minutes=True),
        )

    return delta_info
