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
    format_relative_age,
    pad_display,
    parse_delta,
    short_name,
    short_position,
    team_initials,
)
from nba_sheet.services.metrics import AVERAGED, display_name_for_key
from nba_sheet.services.player_deltas_service import PlayerDeltas
from nba_sheet.services.types import LineupChange, LineupEntry


def _build_changes_rows(
    metric: str, grouped_changes: dict[str, dict[str, list[LineupEntry]]]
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
                added_text = f"➕ {short_name(added_player['Name'])} ({added_player[metric]:.1f})"
            if removed_player:
                removed_text = f"➖ {short_name(removed_player['Name'])}"
            changes_rows.append((short_position(position), added_text, removed_text))
    return changes_rows


def _resolve_conflicts(
    required_players: list[str], ignored_players: list[str], constraint_conflicts: list[str] | None
) -> tuple[list[str], list[str]]:
    ignored_set = {name for name in ignored_players if name}
    computed_conflicts = [name for name in required_players if name in ignored_set]
    filtered_required_players = [name for name in required_players if name not in ignored_set]
    final_conflicts = list(dict.fromkeys((constraint_conflicts or []) + computed_conflicts))
    return filtered_required_players, final_conflicts


def _compute_data_age(
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    flabs_status: str,
    now: datetime | None,
) -> str:
    etr_age = format_relative_age(etr_last_updated, now)
    if flabs_status == "disabled":
        return f"ETR {etr_age}"
    flabs_age = format_relative_age(flabs_last_updated, now)
    return f"ETR {etr_age} | FL {flabs_age}"


def _build_changes_section(
    metric: str, grouped_changes: dict[str, dict[str, list[LineupEntry]]]
) -> NotificationSection | None:
    changes_rows = _build_changes_rows(metric, grouped_changes) if grouped_changes else []
    if not changes_rows:
        return None

    pos_width = max(display_width(p) for p, _, _ in changes_rows)
    added_width = max(display_width(a) for _, a, _ in changes_rows)
    formatted_changes: list[str] = []
    for pos, added_text, removed_text in changes_rows:
        formatted_changes.append(
            f"{pad_display(pos, pos_width)} {pad_display(added_text, added_width)} {removed_text}".rstrip()
        )
    return NotificationSection(title="Changes:", lines=formatted_changes, fenced=True)


def _format_player_delta(raw_delta: str, unit: str) -> str:
    """Render a Player delta as "🟢+2.8 pts" or "🔴-1.5 min"; blank when there is no delta."""
    _, value = parse_delta(raw_delta)
    if value is None:
        return ""
    return f"{'🟢' if value > 0 else '🔴'}{value:+.1f} {unit}"


def _build_deltas_rows(
    deltas_dict: dict[str, PlayerDeltas], grouped_changes: dict[str, dict[str, list[LineupEntry]]]
) -> list[tuple[str, str, str]]:
    rows: list[tuple[str, str, str]] = []
    for position in sorted(grouped_changes.keys(), key=POSITION_ORDER.index):
        for added_player in grouped_changes[position]["added"]:
            delta = deltas_dict.get(added_player["Name"], PlayerDeltas())
            points_text = _format_player_delta(delta.points, "pts")
            minutes_text = _format_player_delta(delta.minutes, "min")
            if points_text or minutes_text:
                rows.append((short_name(added_player["Name"]), points_text, minutes_text))
    return rows


def _build_deltas_section(
    deltas_dict: dict[str, PlayerDeltas], grouped_changes: dict[str, dict[str, list[LineupEntry]]]
) -> NotificationSection | None:
    """One row per added player with a Player delta: name, points delta, minutes delta.

    A column with no delta in any row is dropped; a blank delta in a kept column is padded.
    """
    rows = _build_deltas_rows(deltas_dict, grouped_changes)
    if not rows:
        return None

    columns = [idx for idx in range(3) if any(row[idx] for row in rows)]
    widths = {idx: max(display_width(row[idx]) for row in rows) for idx in columns}
    lines = ["  ".join(pad_display(row[idx], widths[idx]) for idx in columns).rstrip() for row in rows]
    return NotificationSection(title="Deltas:", lines=lines, fenced=True)


def _build_moves_section(
    move_names: list[str], old_positions: dict[str, str], new_positions: dict[str, str]
) -> NotificationSection | None:
    if not move_names:
        return None
    move_lines: list[str] = []
    for name in move_names:
        old_pos = short_position(old_positions.get(name, ""))
        new_pos = short_position(new_positions.get(name, ""))
        move_lines.append(f"🔁 {short_name(name)}: {old_pos} → {new_pos}")
    return NotificationSection(title="Moves:", lines=move_lines, fenced=True)


def _build_change_sections(
    display_name: str,
    data_age: str,
    conflict_names: list[str],
    total_points: float,
    delta_points: float,
    total_salary: int,
    metric: str,
    deltas_dict: dict[str, PlayerDeltas],
    added: list[LineupEntry],
    removed: list[LineupEntry],
    old_lineup: list[LineupEntry],
    new_lineup: list[LineupEntry],
) -> tuple[list[NotificationSection], dict[str, str], dict[str, str]]:
    header_lines = [f"🚨 {display_name} Opto changed ({data_age})"]
    if conflict_names:
        header_lines.append(f"Note: ignored overrides required for {', '.join(conflict_names)}.")
    header_lines.extend([f"Total: {total_points:.1f} pts (Δ {delta_points:+.1f}) | ${total_salary:,}", ""])
    sections = [NotificationSection(title=None, lines=header_lines)]

    old_positions, new_positions = build_position_maps(old_lineup, new_lineup)
    move_names = moved_names(old_positions, new_positions)
    added, removed = filter_moved_players(added, removed, move_names)

    grouped_changes = group_changes_by_position(added, removed)
    changes_section = _build_changes_section(metric, grouped_changes)
    if changes_section is not None:
        sections.append(changes_section)

    deltas_section = _build_deltas_section(deltas_dict, grouped_changes)
    if deltas_section is not None:
        sections.append(deltas_section)

    moves_section = _build_moves_section(move_names, old_positions, new_positions)
    if moves_section is not None:
        sections.append(moves_section)

    sections.append(
        NotificationSection(
            title="Full lineup:",
            lines=build_lineup_table(new_lineup, metric, POSITION_ORDER),
            fenced=True,
        )
    )
    return sections, old_positions, new_positions


def _player_team(name: str, new_lineup: list[LineupEntry]) -> str:
    for entry in new_lineup:
        if entry.get("Name") == name:
            return team_initials(entry.get("Team"))
    return ""


def _build_required_players_section(
    filtered_required_players: list[str], new_lineup: list[LineupEntry]
) -> NotificationSection | None:
    required_rows = [(short_name(player), _player_team(player, new_lineup)) for player in filtered_required_players]
    if not required_rows:
        return None
    name_width = max(display_width(n) for n, _ in required_rows)
    required_lines = [f"{pad_display(name, name_width)}  {team}".rstrip() for name, team in required_rows]
    return NotificationSection(title="Required players:", lines=required_lines, fenced=True)


def _build_ignored_players_section(
    ignored_players: list[str], new_lineup: list[LineupEntry]
) -> NotificationSection | None:
    in_lineup_rows: list[tuple[str, str]] = []
    other_rows: list[tuple[str, str]] = []
    for player in ignored_players:
        row = (short_name(player), _player_team(player, new_lineup))
        (in_lineup_rows if row[1] else other_rows).append(row)
    ignored_rows = in_lineup_rows + other_rows
    if not ignored_rows:
        return None
    name_width = max(display_width(n) for n, _ in ignored_rows)
    ignored_lines = [f"{pad_display(name, name_width)}  {team}".rstrip() for name, team in ignored_rows]
    return NotificationSection(title="Ignored players:", lines=ignored_lines, fenced=True)


def _compute_totals(
    new_lineup: list[LineupEntry], old_lineup: list[LineupEntry], metric: str
) -> tuple[float, int, float]:
    total_points = sum(player[metric] for player in new_lineup)
    total_salary = sum(player["Salary"] for player in new_lineup)
    delta_points = 0.0
    if old_lineup:
        old_total_points = sum(player[metric] for player in old_lineup)
        delta_points = total_points - old_total_points
    return total_points, total_salary, delta_points


def _build_same_as_etr_sections(display_name: str, data_age: str) -> list[NotificationSection]:
    return [
        NotificationSection(
            title=None,
            lines=[
                f"🚨 {display_name} Opto changed ({data_age})",
                "Note: ETR/FL averaged lineup is the same as ETR (players + salary).",
            ],
        )
    ]


def _append_optional_player_sections(
    sections: list[NotificationSection],
    filtered_required_players: list[str],
    ignored_players: list[str],
    new_lineup: list[LineupEntry],
) -> None:
    required_section = _build_required_players_section(filtered_required_players, new_lineup)
    if required_section is not None:
        sections.append(required_section)

    ignored_section = _build_ignored_players_section(ignored_players, new_lineup)
    if ignored_section is not None:
        sections.append(ignored_section)


def _build_notification_for_change(
    change: LineupChange,
    data_age: str,
    final_conflicts: list[str],
    filtered_required_players: list[str],
    ignored_players: list[str],
) -> str:
    metric = change["metric"]
    same_as_etr = bool(change.get("same_as_etr")) and metric == AVERAGED.key
    new_lineup = change.get("new_lineup", [])
    old_lineup = change.get("old_lineup", [])
    display_name = display_name_for_key(metric)

    if same_as_etr:
        sections = _build_same_as_etr_sections(display_name, data_age)
    else:
        deltas_dict = change.get("player_deltas", {})
        total_points, total_salary, delta_points = _compute_totals(new_lineup, old_lineup, metric)
        conflict_names = [short_name(name) for name in final_conflicts if name]
        sections, _old_positions, _new_positions = _build_change_sections(
            display_name,
            data_age,
            conflict_names,
            total_points,
            delta_points,
            total_salary,
            metric,
            deltas_dict,
            change["added"],
            change["removed"],
            old_lineup,
            new_lineup,
        )
        if filtered_required_players or ignored_players:
            _append_optional_player_sections(sections, filtered_required_players, ignored_players, new_lineup)

    return render_sectioned_discord_notification(sections)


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
    required_players = list(required_players or [])
    ignored_players = list(ignored_players or [])
    filtered_required_players, final_conflicts = _resolve_conflicts(
        required_players, ignored_players, constraint_conflicts
    )
    data_age = _compute_data_age(etr_last_updated, flabs_last_updated, flabs_status, now)

    return [
        _build_notification_for_change(change, data_age, final_conflicts, filtered_required_players, ignored_players)
        for change in changes
    ]
