import logging
from typing import Dict, List

logger = logging.getLogger(__name__)


def generate_change_summary(changes: List[Dict], required_players=None):
    """
    Generate a summary of lineup changes, including position changes and required players.

    Args:
        changes (List[Dict]): A list of detected changes in the lineup.
        required_players (List[str]): A list of required players, if any.

    Returns:
        str: A formatted notification message.
    """
    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    summary = []

    for change in changes:
        metric = change["metric"]
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])  # Ensure new lineup is included
        old_lineup = change.get("old_lineup", [])  # Get the old lineup

        summary.append("**🚨 Opto changed! 🚨**\n")

        # create dictionaries of added and removed players
        removed_dict = {player["Name"]: player for player in removed}
        added_dict = {player["Name"]: player for player in added}
        position_changes = []

        # create dictionaries of previous and new lineup positions
        old_positions = {player["Name"]: player["Position"] for player in old_lineup}
        new_positions = {player["Name"]: player["Position"] for player in new_lineup}

        # compare old lineup vs new lineup to detect position changes
        for player_name, new_position in new_positions.items():
            if player_name in old_positions:
                old_position = old_positions[player_name]

                # flag all position changes, including UTIL moves
                if old_position != new_position:
                    position_changes.append((player_name, old_position, new_position))

        # group remaining added and removed players by position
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

        # display added and removed players by position
        for position in sorted_positions:
            changes_for_position = grouped_changes[position]
            added_players = changes_for_position["added"]
            removed_players = changes_for_position["removed"]

            if added_players or removed_players:
                summary.append(f"**📌 {position}:**")
                if added_players:
                    for player in added_players:
                        minutes = player.get("Minutes", 0)
                        summary.append(
                            f"  ➕ **Added:** {player['Name']} "
                            f"(*Pts: {player[metric]:.1f}, Sal: ${player['Salary']}, Mins: ${minutes}*)"
                        )
                if removed_players:
                    for player in removed_players:
                        minutes = player.get("Minutes", 0)
                        summary.append(
                            f"  ➖ **Removed:** {player['Name']} "
                            f"(*Pts: {player[metric]:.1f}, Sal: ${player['Salary']}, Mins: {minutes}*)"
                        )

        # display position changes
        if position_changes:
            summary.append("\n**🔄 Position Changes:**")
            for player_name, old_pos, new_pos in position_changes:
                summary.append(f"   **Moved:** {player_name} (*{old_pos} → {new_pos}*)")

        # display updated Full Lineup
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
                f"(*{metric}: {player[metric]:.1f}, Sal: ${player['Salary']}, Mins: ${player['Minutes']}*)"
            )

        summary.append("\n**🏀 Lineup Summary:**")
        summary.append(f"- **Total {metric}: {total_points:.1f}**")
        summary.append(f"- **Total Salary: ${total_salary:,}**")

    # include Required Players (if any)
    if required_players:
        summary.append("\n**🔹 Required Players:**")
        for player in required_players:
            summary.append(f"- **{player}** ✅ (specified in sheet)")

    summary.append("")  # blank line for separation
    return "\n".join(summary)
