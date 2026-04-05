from __future__ import annotations

from datetime import datetime

from nba_sheet.services.discord_notification_builder import NotificationSection, render_sectioned_discord_notification
from nba_sheet.services.lineup_notification_derivation import (
    POSITION_ORDER,
    build_position_maps,
    filter_moved_players,
    group_changes_by_position,
    moved_names,
)
from nba_sheet.services.lineup_notification_rendering import (
    build_lineup_table,
    display_width,
    format_delta_value,
    format_relative_age,
    pad_display,
    parse_delta,
    short_name,
    short_position,
    team_initials,
)
from nba_sheet.services.player_deltas_service import PlayerDeltas, update_and_get_player_deltas
from nba_sheet.services.types import LineupChange, LineupEntry

METRIC_DISPLAY_MAP = {
    "ETR DK Points": "ETR",
    "FL DK Points": "FL",
    "Averaged DK Points": "ETR/FL Averaged",
}


def generate_change_summary(changes: list[LineupChange], required_players: list[str] | None = None) -> str:
    summary: list[str] = []

    for change in changes:
        metric = change["metric"]
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])
        old_lineup = change.get("old_lineup", [])

        delta_input_players = new_lineup + removed
        deltas_dict = update_and_get_player_deltas(delta_input_players, metric)

        display_name = METRIC_DISPLAY_MAP.get(metric, metric)
        summary.append(f"**🚨 {display_name} Opto changed! 🚨**\n")

        removed_dict = {player["Name"]: player for player in removed}
        added_dict = {player["Name"]: player for player in added}
        position_changes: list[tuple[str, str, str]] = []

        old_positions, new_positions = build_position_maps(old_lineup, new_lineup)
        for player_name, new_position in new_positions.items():
            if player_name in old_positions:
                old_position = old_positions[player_name]
                if old_position != new_position:
                    position_changes.append((player_name, old_position, new_position))

        grouped_changes = group_changes_by_position(list(added_dict.values()), list(removed_dict.values()))
        sorted_positions = sorted(grouped_changes.keys(), key=POSITION_ORDER.index)
        for position in sorted_positions:
            changes_for_position = grouped_changes[position]
            added_players = changes_for_position["added"]
            removed_players = changes_for_position["removed"]

            if added_players or removed_players:
                summary.append(f"**📌 {position}:**")
                for player in added_players:
                    delta = deltas_dict.get(player["Name"], PlayerDeltas())
                    summary.append(
                        f"  ➕ **Added:** {player['Name']} "
                        f"(*Sal: ${player['Salary']}, Pts: {player[metric]:.1f}{delta.points}, "
                        f"Mins: {player['Minutes']:.1f}{delta.minutes}*)"
                    )
                for player in removed_players:
                    delta = deltas_dict.get(player["Name"], PlayerDeltas())
                    summary.append(
                        f"  ➖ **Removed:** {player['Name']} "
                        f"(*Sal: ${player['Salary']}, Pts: {player[metric]:.1f}{delta.points}, "
                        f"Mins: {player['Minutes']:.1f}{delta.minutes}*)"
                    )

        if position_changes:
            summary.append("\n**🔄 Position Changes:**")
            for player_name, old_pos, new_pos in position_changes:
                summary.append(f"   **Moved:** {player_name} (*{old_pos} → {new_pos}*)")

        summary.append("\n**📝 Updated Full Lineup:**")
        sorted_lineup = sorted(new_lineup, key=lambda x: POSITION_ORDER.index(x["Position"]))

        total_points = 0.0
        total_salary = 0
        for player in sorted_lineup:
            total_points += float(player[metric])
            total_salary += int(player["Salary"])
            delta = deltas_dict.get(player["Name"], PlayerDeltas())
            summary.append(
                f"- **{player['Position']}: {player['Name']}** "
                f"(*Sal: ${player['Salary']}, {metric}: {player[metric]:.1f}{delta.points}, "
                f"Mins: {player['Minutes']:.1f}{delta.minutes}*)"
            )

        summary.append("\n**🏀 Lineup Summary:**")
        delta_points = 0.0
        delta_salary = 0
        if old_lineup:
            old_total_points = sum(float(player[metric]) for player in old_lineup)
            old_total_salary = sum(int(player["Salary"]) for player in old_lineup)
            delta_points = total_points - old_total_points
            delta_salary = total_salary - old_total_salary

        summary.append(
            f"- **Total {metric}: {total_points:.1f}{f' ({delta_points:+.1f})' if delta_points != 0 else ''}**"
        )
        summary.append(f"- **Total Salary: ${total_salary:,}{f' ({delta_salary:+,})' if delta_salary != 0 else ''}**")

    if required_players:
        summary.append("\n**🔹 Required Players:**")
        for player in required_players:
            summary.append(f"- **{player}** ✅ (specified in sheet)")

    summary.append("")
    return "\n".join(summary)


def _build_changes_rows(
    metric: str, deltas_dict: dict[str, PlayerDeltas], grouped_changes: dict[str, dict[str, list[LineupEntry]]]
) -> list[tuple[str, str, str]]:
    changes_rows: list[tuple[str, str, str]] = []
    sorted_positions = sorted(grouped_changes.keys(), key=POSITION_ORDER.index)
    for position in sorted_positions:
        added_players = grouped_changes[position]["added"]
        removed_players = grouped_changes[position]["removed"]
        row_count = max(len(added_players), len(removed_players))
        for idx in range(row_count):
            added_player = added_players[idx] if idx < len(added_players) else None
            removed_player = removed_players[idx] if idx < len(removed_players) else None
            if not added_player and not removed_player:
                continue
            added_text = ""
            removed_text = ""
            if added_player:
                delta = deltas_dict.get(added_player["Name"], PlayerDeltas())
                emoji, value = parse_delta(delta.points)
                delta_display = format_delta_value(emoji, value)
                if delta_display:
                    added_text = f"➕ {short_name(added_player['Name'])} ({added_player[metric]:.1f} {delta_display})"
                else:
                    added_text = f"➕ {short_name(added_player['Name'])} ({added_player[metric]:.1f})"
            if removed_player:
                removed_text = f"➖ {short_name(removed_player['Name'])}"
            changes_rows.append((short_position(position), added_text, removed_text))
    return changes_rows


def generate_compact_change_notifications(
    changes: list[LineupChange],
    required_players: list[str] | None = None,
    ignored_players: list[str] | None = None,
    constraint_conflicts: list[str] | None = None,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
    flabs_status: str = "available",
    now: datetime | None = None,
) -> list[str]:
    messages: list[str] = []
    required_players = list(required_players or [])
    ignored_players = list(ignored_players or [])
    ignored_set = {name for name in ignored_players if name}
    computed_conflicts = [name for name in required_players if name in ignored_set]
    filtered_required_players = [name for name in required_players if name not in ignored_set]
    final_conflicts = list(dict.fromkeys((constraint_conflicts or []) + computed_conflicts))
    etr_age = format_relative_age(etr_last_updated, now)
    if flabs_status == "disabled":
        data_age = f"ETR {etr_age}"
    else:
        flabs_age = format_relative_age(flabs_last_updated, now)
        data_age = f"ETR {etr_age} | FL {flabs_age}"

    for change in changes:
        metric = change["metric"]
        same_as_etr = bool(change.get("same_as_etr")) and metric == "Averaged DK Points"
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])
        old_lineup = change.get("old_lineup", [])
        deltas_dict = update_and_get_player_deltas(new_lineup, metric)

        total_points = sum(player[metric] for player in new_lineup)
        total_salary = sum(player["Salary"] for player in new_lineup)
        delta_points = 0.0
        if old_lineup:
            old_total_points = sum(player[metric] for player in old_lineup)
            delta_points = total_points - old_total_points

        display_name = METRIC_DISPLAY_MAP.get(metric, metric)
        conflict_names = [short_name(name) for name in final_conflicts if name]
        sections: list[NotificationSection] = []
        if same_as_etr:
            sections.append(
                NotificationSection(
                    title=None,
                    lines=[
                        f"🚨 {display_name} Opto changed ({data_age})",
                        "Note: ETR/FL averaged lineup is the same as ETR (players + salary).",
                    ],
                )
            )
        else:
            header_lines = [f"🚨 {display_name} Opto changed ({data_age})"]
            if conflict_names:
                header_lines.append(f"Note: ignored overrides required for {', '.join(conflict_names)}.")
            header_lines.extend([f"Total: {total_points:.1f} pts (Δ {delta_points:+.1f}) | ${total_salary:,}", ""])
            sections.append(NotificationSection(title=None, lines=header_lines))

            old_positions, new_positions = build_position_maps(old_lineup, new_lineup)
            move_names = moved_names(old_positions, new_positions)
            added, removed = filter_moved_players(added, removed, move_names)
            grouped_changes = group_changes_by_position(added, removed)
            changes_rows = _build_changes_rows(metric, deltas_dict, grouped_changes) if grouped_changes else []

            if changes_rows:
                pos_width = max(display_width(p) for p, _, _ in changes_rows)
                added_width = max(display_width(a) for _, a, _ in changes_rows)
                formatted_changes: list[str] = []
                for pos, added_text, removed_text in changes_rows:
                    formatted_changes.append(
                        f"{pad_display(pos, pos_width)} {pad_display(added_text, added_width)} {removed_text}".rstrip()
                    )
                sections.append(NotificationSection(title="Changes:", lines=formatted_changes, fenced=True))

            if move_names:
                move_lines: list[str] = []
                for name in move_names:
                    old_pos = short_position(old_positions.get(name, ""))
                    new_pos = short_position(new_positions.get(name, ""))
                    move_lines.append(f"🔁 {short_name(name)}: {old_pos} → {new_pos}")
                sections.append(NotificationSection(title="Moves:", lines=move_lines, fenced=True))

            sections.append(
                NotificationSection(
                    title="Full lineup:",
                    lines=build_lineup_table(new_lineup, metric, POSITION_ORDER),
                    fenced=True,
                )
            )

        if filtered_required_players and not same_as_etr:
            required_rows: list[tuple[str, str]] = []
            for player in filtered_required_players:
                display_name = short_name(player)
                team = ""
                for entry in new_lineup:
                    if entry.get("Name") == player:
                        team = team_initials(entry.get("Team"))
                        break
                required_rows.append((display_name, team))
            if required_rows:
                name_width = max(display_width(n) for n, _ in required_rows)
                required_lines: list[str] = []
                for name, team in required_rows:
                    required_lines.append(f"{pad_display(name, name_width)}  {team}".rstrip())
                sections.append(NotificationSection(title="Required players:", lines=required_lines, fenced=True))

        if ignored_players and not same_as_etr:
            in_lineup_rows: list[tuple[str, str]] = []
            other_rows: list[tuple[str, str]] = []
            for player in ignored_players:
                display_name = short_name(player)
                team = ""
                for entry in new_lineup:
                    if entry.get("Name") == player:
                        team = team_initials(entry.get("Team"))
                        break
                row = (display_name, team)
                if team:
                    in_lineup_rows.append(row)
                else:
                    other_rows.append(row)
            ignored_rows = in_lineup_rows + other_rows
            if ignored_rows:
                name_width = max(display_width(n) for n, _ in ignored_rows)
                ignored_lines = []
                for name, team in ignored_rows:
                    ignored_lines.append(f"{pad_display(name, name_width)}  {team}".rstrip())
                sections.append(NotificationSection(title="Ignored players:", lines=ignored_lines, fenced=True))

        messages.append(render_sectioned_discord_notification(sections))

    return messages
