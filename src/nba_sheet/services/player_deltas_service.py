import json
import os
from dataclasses import dataclass
from typing import cast

from nba_sheet import config as app_config
from nba_sheet.services.metrics import ETR
from nba_sheet.services.types import ProjectionSnapshot, ProjectionTable
from nba_sheet.utils import to_float

ETR_PLAYER_DATA_FILE = str(app_config.etr_player_data_path())

# ETR freshness cache only; Player deltas come from the notification state's baseline snapshot.
METRIC_CACHE_FILES = {
    ETR.key: ETR_PLAYER_DATA_FILE,
}


@dataclass
class PlayerDeltas:
    points: str = ""
    minutes: str = ""


def save_etr_player_data(data_dict: ProjectionTable) -> None:
    """Save the full ETR player dictionary to a JSON file."""
    save_projection_data(ETR.key, data_dict)


def save_projection_data(metric: str, data_dict: ProjectionTable) -> None:
    """Save the full projection dictionary to a metric-specific JSON file."""
    path = METRIC_CACHE_FILES.get(metric)
    if not path:
        return
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data_dict, file, indent=4)


def load_etr_player_data() -> ProjectionTable:
    """Load the full ETR player dictionary from a JSON file."""
    return load_projection_data(ETR.key)


def load_projection_data(metric: str) -> ProjectionTable:
    """Load the full projection dictionary from a metric-specific JSON file."""
    path = METRIC_CACHE_FILES.get(metric)
    if not path or not os.path.exists(path):
        return cast(ProjectionTable, {})
    with open(path, "r", encoding="utf-8") as file:
        return cast(ProjectionTable, json.load(file))


def build_projection_snapshot(table: ProjectionTable, projection_field: str) -> ProjectionSnapshot:
    """Capture each player's projected points (from the Projection field) and minutes."""
    return {
        name: {
            "points": to_float(record.get(projection_field)),
            "minutes": to_float(record.get("Minutes")),
        }
        for name, record in table.items()
    }


def compute_delta(
    current_value: float,
    previous_value: float | None,
    is_minutes: bool = False,
) -> str:
    """Format a Player delta: blank without a baseline or when unchanged, else the signed change."""
    if previous_value is None:
        return ""
    delta = round(current_value - previous_value, 1)
    if delta == 0:
        return ""
    emoji = "🟢" if delta > 0 else "🔻"
    sign = "+" if delta > 0 else ""
    label = "Min" if is_minutes else "Pts"
    return f" ({emoji} {sign}{delta:.1f} {label})"


def compute_player_deltas(current: ProjectionSnapshot, baseline: ProjectionSnapshot | None) -> dict[str, PlayerDeltas]:
    """Compute each current player's Player delta against the Metric's baseline snapshot."""
    baseline = baseline or {}
    deltas: dict[str, PlayerDeltas] = {}
    for name, projection in current.items():
        previous = baseline.get(name)
        if previous is None:
            deltas[name] = PlayerDeltas()
            continue
        deltas[name] = PlayerDeltas(
            points=compute_delta(projection["points"], previous["points"]),
            minutes=compute_delta(projection["minutes"], previous["minutes"], is_minutes=True),
        )
    return deltas
