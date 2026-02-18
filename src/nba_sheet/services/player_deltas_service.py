import json
import os
from dataclasses import dataclass
from typing import cast

from nba_sheet import config as app_config
from nba_sheet.services.types import LineupEntry, ProjectionRecord, ProjectionTable

ETR_PLAYER_DATA_FILE = str(app_config.etr_player_data_path())
FLABS_PLAYER_DATA_FILE = str(app_config.flabs_player_data_path())
AVERAGED_PLAYER_DATA_FILE = str(app_config.averaged_player_data_path())

METRIC_CACHE_FILES = {
    "ETR DK Points": ETR_PLAYER_DATA_FILE,
    "FL DK Points": FLABS_PLAYER_DATA_FILE,
    "Averaged DK Points": AVERAGED_PLAYER_DATA_FILE,
    "DK Points": ETR_PLAYER_DATA_FILE,
    "Avg DK Points": AVERAGED_PLAYER_DATA_FILE,
}


@dataclass
class PlayerDeltas:
    points: str = ""
    minutes: str = ""


def save_etr_player_data(data_dict: ProjectionTable) -> None:
    """Save the full ETR player dictionary to a JSON file."""
    save_projection_data("ETR DK Points", data_dict)


def save_projection_data(metric: str, data_dict: ProjectionTable) -> None:
    """Save the full projection dictionary to a metric-specific JSON file."""
    path = METRIC_CACHE_FILES.get(metric)
    if not path:
        return
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data_dict, file, indent=4)


def load_etr_player_data() -> ProjectionTable:
    """Load the full ETR player dictionary from a JSON file."""
    return load_projection_data("ETR DK Points")


def load_projection_data(metric: str) -> ProjectionTable:
    """Load the full projection dictionary from a metric-specific JSON file."""
    path = METRIC_CACHE_FILES.get(metric)
    if not path or not os.path.exists(path):
        return cast(ProjectionTable, {})
    with open(path, "r", encoding="utf-8") as file:
        return cast(ProjectionTable, json.load(file))


def compute_delta(
    current_value: float,
    previous_value: float,
    is_minutes: bool = False,
) -> str:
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


def update_and_get_player_deltas(current_players: list[LineupEntry], metric: str) -> dict[str, PlayerDeltas]:
    """
    Compare current players to previously saved ETR data and compute deltas.

    Args:
        current_players (List[Dict]): Current list of players with metric and Minutes
        metric (str): The scoring metric, e.g. "DK Points"

    Returns:
        Dict[str, PlayerDeltas]: Mapping of player name to deltas for points and minutes.
    """
    previous_data: ProjectionTable = load_projection_data(metric)
    delta_info: dict[str, PlayerDeltas] = {}

    for player in current_players:
        name: str | None = player.get("Name")
        points_key: str = metric if metric in player else "DK Points"
        curr_pts = float(player.get(points_key, 0))
        curr_min = float(player.get("Minutes", 0))

        prev_entry: ProjectionRecord = previous_data.get(name, {}) if name else {}
        prev_pts: float = float(
            prev_entry.get(points_key) or prev_entry.get("DK Points") or prev_entry.get("Avg DK Points") or 0
        )
        prev_min_raw = prev_entry.get("Minutes", 0)
        try:
            prev_min = float(prev_min_raw)
        except (TypeError, ValueError):
            prev_min = 0.0

        if name:
            delta_info[name] = PlayerDeltas(
                points=compute_delta(curr_pts, prev_pts),
                minutes=compute_delta(curr_min, prev_min, is_minutes=True),
            )

    return delta_info
