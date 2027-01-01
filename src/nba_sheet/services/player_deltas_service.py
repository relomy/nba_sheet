import json
import os
from typing import cast

from nba_sheet import config as app_config
from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.types import PlayerDeltas, ProjectionSnapshot, ProjectionTable
from nba_sheet.utils import to_float

# ETR freshness cache only; Player deltas come from the notification state's baseline snapshot.
ETR_PLAYER_DATA_FILE = str(app_config.etr_player_data_path())


def save_etr_player_data(data_dict: ProjectionTable) -> None:
    """Save the full ETR player dictionary to a JSON file.

    Swapped in whole from a temp file of this process's own: overlapping runs read and write it.
    """
    atomic_write_text(ETR_PLAYER_DATA_FILE, json.dumps(data_dict, indent=4), tmp_suffix=f".{os.getpid()}.tmp")


def load_etr_player_data() -> ProjectionTable:
    """Load the full ETR player dictionary from a JSON file."""
    if not os.path.exists(ETR_PLAYER_DATA_FILE):
        return {}
    with open(ETR_PLAYER_DATA_FILE, encoding="utf-8") as file:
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
            minutes_before=previous["minutes"],
            minutes_now=projection["minutes"],
        )
    return deltas
