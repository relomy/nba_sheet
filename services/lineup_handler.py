import json
import logging
from typing import Dict, List

LINEUP_FILE = "optimized_lineups.json"
logger = logging.getLogger(__name__)


def load_lineups() -> Dict[str, dict]:
    """Load the previous lineups from the JSON file."""
    try:
        with open(LINEUP_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        logger.warning("No valid lineups file found. Treating as first run.")
        return {}


def save_lineups(lineups: Dict[str, dict]) -> None:
    """Save the current lineups to the JSON file."""
    try:
        with open(LINEUP_FILE, "w", encoding="utf-8") as file:
            json.dump(lineups, file, indent=4)
        logger.info("Lineups successfully saved to %s.", LINEUP_FILE)
    except Exception as e:
        logger.error("Failed to save lineups: %s", e)


def compare_lineups(
    old_lineups: Dict[str, dict], new_lineups: Dict[str, dict]
) -> List[Dict]:
    """
    Compare old and new lineups and detect changes.

    Args:
        old_lineups (Dict[str, dict]): Previously stored lineups.
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of changes for each metric.
    """
    changes = []
    for metric, new_lineup in new_lineups.items():
        old_lineup = old_lineups.get(metric, {})

        # Extract lineup lists
        old_lineup_players = old_lineup.get("Lineup", [])
        new_lineup_players = new_lineup.get("Lineup", [])

        # Convert to dictionaries for easy lookup
        old_players_dict = {p["Name"]: p for p in old_lineup_players}
        new_players_dict = {p["Name"]: p for p in new_lineup_players}

        # Determine added and removed players
        added = [
            new_players_dict[name]
            for name in new_players_dict
            if name not in old_players_dict
        ]
        removed = [
            old_players_dict[name]
            for name in old_players_dict
            if name not in new_players_dict
        ]

        # **Now we add old_lineup to the changes dict**
        if added or removed:
            changes.append(
                {
                    "metric": metric,
                    "added": added,
                    "removed": removed,
                    "new_lineup": new_lineup_players,  # Store the new lineup
                    "old_lineup": old_lineup_players,  # Store the old lineup ✅
                }
            )
            logger.info("Lineup changed for '%s'.", metric)
            logger.debug("Added: %s", added)
            logger.debug("Removed: %s", removed)

    return changes


def process_lineups(new_lineups: Dict[str, dict]) -> List[Dict]:
    """
    Handle the lineup processing flow.

    Args:
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of detected changes.
    """
    # Load previous lineups
    old_lineups = load_lineups()

    # Compare lineups
    changes = compare_lineups(old_lineups, new_lineups)

    # Save the new lineups after processing
    save_lineups(new_lineups)

    return changes
