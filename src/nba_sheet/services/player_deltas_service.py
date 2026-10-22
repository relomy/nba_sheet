import json
import os
from dataclasses import dataclass
from typing import cast

from nba_sheet import config as app_config
from nba_sheet.services.types import ProjectionSnapshot, ProjectionTable
from nba_sheet.utils import to_float

# ETR freshness cache only; Player deltas come from the notification state's baseline snapshot.
ETR_PLAYER_DATA_FILE = str(app_config.etr_player_data_path())


@dataclass(frozen=True)
class PlayerDeltas:
    """A player's change in projected points and minutes; ``None`` where there is none to show."""

    points: float | None = None
    minutes: float | None = None


def save_etr_player_data(data_dict: ProjectionTable) -> None:
    """Save the full ETR player dictionary to a JSON file."""
    with open(ETR_PLAYER_DATA_FILE, "w", encoding="utf-8") as file:
        json.dump(data_dict, file, indent=4)


def load_etr_player_data() -> ProjectionTable:
    """Load the full ETR player dictionary from a JSON file."""
    if not os.path.exists(ETR_PLAYER_DATA_FILE):
        return cast(ProjectionTable, {})
    with open(ETR_PLAYER_DATA_FILE, "r", encoding="utf-8") as file:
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


def _player_delta(current_value: float, previous_value: float) -> float | None:
    """The change rounded to one decimal, or ``None`` when it rounds to zero."""
    delta = round(current_value - previous_value, 1)
    return delta if delta != 0 else None


def compute_player_deltas(current: ProjectionSnapshot, baseline: ProjectionSnapshot | None) -> dict[str, PlayerDeltas]:
    """Compute each current player's Player delta against the Metric's baseline snapshot.

    A player with no baseline entry has no delta; a baseline of 0 gives the full change.
    """
    baseline = baseline or {}
    deltas: dict[str, PlayerDeltas] = {}
    for name, projection in current.items():
        previous = baseline.get(name)
        if previous is None:
            deltas[name] = PlayerDeltas()
            continue
        deltas[name] = PlayerDeltas(
            points=_player_delta(projection["points"], previous["points"]),
            minutes=_player_delta(projection["minutes"], previous["minutes"]),
        )
    return deltas
