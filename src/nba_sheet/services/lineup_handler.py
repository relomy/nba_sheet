import json
import logging

from nba_sheet import config as app_config
from nba_sheet.services.player_deltas_service import update_and_get_player_deltas
from nba_sheet.services.types import LineupChange, OptimalLineups, StoredLineups

LINEUP_FILE: str = str(app_config.optimized_lineups_path())
logger = logging.getLogger(__name__)


def load_lineups() -> StoredLineups:
    """Load the previous lineups from the JSON file."""
    try:
        with open(LINEUP_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        logger.warning("No valid lineups file found. Treating as first run.")
        return {}


def save_lineups(lineups: StoredLineups) -> None:
    """Save the current lineups to the JSON file."""
    try:
        with open(LINEUP_FILE, "w", encoding="utf-8") as file:
            json.dump(lineups, file, indent=4)
        logger.info("Lineups successfully saved to %s.", LINEUP_FILE)
    except Exception as e:
        logger.error("Failed to save lineups: %s", e)


def compare_lineups(old_lineups: StoredLineups, new_lineups: OptimalLineups) -> list[LineupChange]:
    """
    Compare old and new lineups and detect changes.

    Args:
        old_lineups (Dict[str, dict]): Previously stored lineups.
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of changes for each metric.
    """
    changes: list[LineupChange] = []
    for metric, new_lineup in new_lineups.items():
        old_lineup = old_lineups.get(metric, {})

        # Extract lineup lists
        old_lineup_players = old_lineup.get("Lineup", [])
        new_lineup_players = new_lineup.get("Lineup", [])

        # Convert to dictionaries for easy lookup
        old_players_dict = {p["Name"]: p for p in old_lineup_players}
        new_players_dict = {p["Name"]: p for p in new_lineup_players}

        # Determine added and removed players
        added = [new_players_dict[name] for name in new_players_dict if name not in old_players_dict]
        removed = [old_players_dict[name] for name in old_players_dict if name not in new_players_dict]

        if added or removed:
            changes.append(
                {
                    "metric": metric,
                    "added": added,
                    "removed": removed,
                    "new_lineup": new_lineup_players,
                    "old_lineup": old_lineup_players,
                }
            )
            logger.info("Lineup changed for '%s'.", metric)
            logger.debug("Added: %s", added)
            logger.debug("Removed: %s", removed)

    return changes


def inject_deltas(new_lineups: OptimalLineups) -> None:
    """
    Add delta_points and delta_minutes to each player in the new lineups using historical ETR data.
    """
    for metric, lineup_data in new_lineups.items():
        players = lineup_data.get("Lineup", [])
        if players:
            delta_info = update_and_get_player_deltas(players, metric)
            for player in players:
                name = player["Name"]
                deltas = delta_info.get(name)
                if deltas:
                    player["delta_points"] = deltas.points
                    player["delta_minutes"] = deltas.minutes


def _merge_lineups(
    old_lineups: StoredLineups,
    new_lineups: OptimalLineups,
    persist_metrics: set[str] | None = None,
) -> StoredLineups:
    if persist_metrics is None:
        return {**old_lineups, **new_lineups}

    merged = dict(old_lineups)
    for metric in persist_metrics:
        lineup = new_lineups.get(metric)
        if lineup is not None:
            merged[metric] = lineup
    return merged


def process_lineups(new_lineups: OptimalLineups, persist_metrics: set[str] | None = None) -> list[LineupChange]:
    """
    Handle the lineup processing flow.

    Args:
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of detected changes.
    """

    # load previous lineups
    old_lineups = load_lineups()
    inject_deltas(new_lineups)
    changes = compare_lineups(old_lineups, new_lineups)

    # preserve any prior metrics that weren't produced this run (e.g., missing FLabs)
    merged_lineups = _merge_lineups(old_lineups, new_lineups, persist_metrics=persist_metrics)
    save_lineups(merged_lineups)
    return changes
