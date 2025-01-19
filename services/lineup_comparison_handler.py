import logging
from typing import List, Dict

logger = logging.getLogger(__name__)


def generate_change_summary(changes: List[Dict]) -> str:
    """
    Generate a summary of changes in a Discord-friendly format.

    Args:
        changes (List[Dict]): A list of changes, each with 'metric', 'added', and 'removed'.

    Returns:
        str: A formatted summary of changes with emojis and Discord Markdown.
    """
    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    summary = []

    for change in changes:
        metric = change["metric"]
        added = change["added"]
        removed = change["removed"]

        summary.append(f"**🚨 Opto changed! 🚨**\n")

        # Group changes by position
        position_changes = {}
        for player in added:
            position = player["Position"]
            position_changes.setdefault(position, {"added": [], "removed": []})
            position_changes[position]["added"].append(player)

        for player in removed:
            position = player["Position"]
            position_changes.setdefault(position, {"added": [], "removed": []})
            position_changes[position]["removed"].append(player)

        # Sort by predefined position order
        sorted_positions = sorted(position_changes.keys(), key=position_order.index)

        # Format changes for each position
        for position in sorted_positions:
            changes_for_position = position_changes[position]
            added_players = changes_for_position["added"]
            removed_players = changes_for_position["removed"]

            if added_players or removed_players:
                summary.append(f"**📌 {position}:**")
                if added_players:
                    for player in added_players:
                        summary.append(
                            f"  ➕ **Added:** {player['Name']} "
                            f"(*Points: {player[metric]:.1f}, Salary: ${player['Salary']}*)"
                        )
                if removed_players:
                    for player in removed_players:
                        summary.append(
                            f"  ➖ **Removed:** {player['Name']} "
                            f"(*Points: {player[metric]:.1f}, Salary: ${player['Salary']}*)"
                        )

        # Add a blank line for separation between metrics
        summary.append("")

    return "\n".join(summary)
