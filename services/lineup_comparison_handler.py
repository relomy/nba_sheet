import logging
from typing import Dict, List

logger = logging.getLogger(__name__)


def generate_change_summary(changes: List[Dict]) -> str:
    """
    Generate a summary of changes in a Discord-friendly format, including full lineup and position changes.

    Args:
        changes (List[Dict]): A list of changes, each with 'metric', 'added', 'removed', and 'new_lineup'.

    Returns:
        str: A formatted summary of changes with emojis and Discord Markdown.
    """
    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    summary = []

    for change in changes:
        metric = change["metric"]
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])  # Ensure new lineup is included

        summary.append("**🚨 Opto changed! 🚨**\n")

        # Detect position changes
        removed_dict = {player["Name"]: player for player in removed}
        added_dict = {player["Name"]: player for player in added}
        position_changes = []

        for player_name, removed_player in removed_dict.items():
            if player_name in added_dict:
                new_position = added_dict[player_name]["Position"]
                old_position = removed_player["Position"]
                if new_position != old_position:
                    position_changes.append((player_name, old_position, new_position))
                    # Remove from added/removed to avoid duplicate reporting
                    del added_dict[player_name]
                    del removed_dict[player_name]

        # Group remaining changes by position
        grouped_changes = {}
        for player in added_dict.values():
            position = player["Position"]
            grouped_changes.setdefault(position, {"added": [], "removed": []})
            grouped_changes[position]["added"].append(player)

        for player in removed_dict.values():
            position = player["Position"]
            grouped_changes.setdefault(position, {"added": [], "removed": []})
            grouped_changes[position]["removed"].append(player)

        # Sort by predefined position order
        sorted_positions = sorted(grouped_changes.keys(), key=position_order.index)

        # Format changes for each position
        for position in sorted_positions:
            changes_for_position = grouped_changes[position]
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

        # Format position changes
        if position_changes:
            summary.append("**🔄 Position Changes:**")
            for player_name, old_pos, new_pos in position_changes:
                summary.append(
                    f"  🔄 **Moved:** {player_name} (*{old_pos} → {new_pos}*)"
                )

        # Add a formatted full lineup display
        summary.append("\n**📝 Updated Full Lineup:**")
        sorted_lineup = sorted(
            new_lineup, key=lambda x: position_order.index(x["Position"])
        )

        total_points = 0
        total_salary = 0

        for player in sorted_lineup:
            total_points += player[metric]
            total_salary += player["Salary"]
            summary.append(
                f"- **{player['Position']}: {player['Name']}** "
                f"(*{metric}: {player[metric]:.1f}, Salary: ${player['Salary']}*)"
            )

        # Append totals at the bottom of the lineup
        summary.append("\n**🏀 Lineup Summary:**")
        summary.append(f"- **Total {metric}: {total_points:.1f}**")
        summary.append(f"- **Total Salary: ${total_salary:,}**")

        # Add a blank line for separation between metrics
        summary.append("")

    return "\n".join(summary)
