import logging
from typing import Dict, List

from services.player_deltas_service import PlayerDeltas, update_and_get_player_deltas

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

    metric_display_map = {
        "ETR DK Points": "ETR",
        "FL DK Points": "FL",
        "Averaged DK Points": "ETR/FL Averaged",
    }

    for change in changes:
        metric = change["metric"]
        delta_metric = metric
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])
        old_lineup = change.get("old_lineup", [])

        # Compute deltas for new + removed players
        delta_input_players = new_lineup + removed
        deltas_dict = update_and_get_player_deltas(delta_input_players, delta_metric)

        display_name = metric_display_map.get(metric, metric)
        summary.append(f"**🚨 {display_name} Opto changed! 🚨**\n")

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

        # sort by position order
        sorted_positions = sorted(grouped_changes.keys(), key=position_order.index)

        # display added and removed players by position
        for position in sorted_positions:
            changes_for_position = grouped_changes[position]
            added_players = changes_for_position["added"]
            removed_players = changes_for_position["removed"]

            if added_players or removed_players:
                summary.append(f"**📌 {position}:**")
                for player in added_players:
                    delta = deltas_dict.get(player["Name"], PlayerDeltas())
                    summary.append(
                        f"  ➕ **Added:** {player['Name']} (*Sal: ${player['Salary']}, Pts: {player[metric]:.1f}{delta.points}, Mins: {player['Minutes']:.1f}{delta.minutes}*)"
                    )
                for player in removed_players:
                    delta = deltas_dict.get(player["Name"], PlayerDeltas())
                    summary.append(
                        f"  ➖ **Removed:** {player['Name']} (*Sal: ${player['Salary']}, Pts: {player[metric]:.1f}{delta.points}, Mins: {player['Minutes']:.1f}{delta.minutes}*)"
                    )

        if position_changes:
            summary.append("\n**🔄 Position Changes:**")
            for player_name, old_pos, new_pos in position_changes:
                summary.append(f"   **Moved:** {player_name} (*{old_pos} → {new_pos}*)")

        summary.append("\n**📝 Updated Full Lineup:**")
        sorted_lineup = sorted(
            new_lineup, key=lambda x: position_order.index(x["Position"])
        )

        total_points = 0
        total_salary = 0

        for player in sorted_lineup:
            total_points += player[metric]
            total_salary += player["Salary"]
            delta = deltas_dict.get(player["Name"], PlayerDeltas())
            summary.append(
                f"- **{player['Position']}: {player['Name']}** (*Sal: ${player['Salary']}, {metric}: {player[metric]:.1f}{delta.points}, Mins: {player['Minutes']:.1f}{delta.minutes}*)"
            )

        summary.append("\n**🏀 Lineup Summary:**")

        # calculate deltas if old lineup exists
        old_total_points = 0
        old_total_salary = 0
        delta_points = 0
        delta_salary = 0
        if old_lineup:
            old_total_points = sum(player[metric] for player in old_lineup)
            old_total_salary = sum(player["Salary"] for player in old_lineup)
            delta_points = total_points - old_total_points
            delta_salary = total_salary - old_total_salary

        summary.append(
            f"- **Total {metric}: {total_points:.1f}{f' ({delta_points:+.1f})' if delta_points != 0 else ''}**"
        )
        summary.append(
            f"- **Total Salary: ${total_salary:,}{f' ({delta_salary:+,})' if delta_salary != 0 else ''}**"
        )

    if required_players:
        summary.append("\n**🔹 Required Players:**")
        for player in required_players:
            summary.append(f"- **{player}** ✅ (specified in sheet)")

    summary.append("")
    return "\n".join(summary)
