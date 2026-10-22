from __future__ import annotations

from datetime import datetime

from nba_sheet.services.discord_notification_builder import NotificationSection, render_sectioned_discord_notification
from nba_sheet.services.lineup_diff_table import build_lineup_diff_table
from nba_sheet.services.lineup_headline import build_headline
from nba_sheet.services.lineup_notification_derivation import (
    build_position_maps,
    filter_moved_players,
    moved_names,
)
from nba_sheet.services.lineup_notification_rendering import (
    display_names,
    display_width,
    format_relative_age,
    pad_display,
    short_name,
    team_initials,
)
from nba_sheet.services.lineup_why_line import build_why_line
from nba_sheet.services.metrics import display_name_for_key
from nba_sheet.services.types import LineupChange, LineupEntry, PlayerDeltas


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
    return f"ETR {etr_age} · FL {flabs_age}"


def _headline_lines(
    display_name: str,
    data_age: str,
    total_points: float,
    delta_points: float | None,
    added: list[LineupEntry],
    names: dict[str, str],
    player_deltas: dict[str, PlayerDeltas],
    no_baseline: bool,
) -> list[str]:
    """The headline, then the ``-#`` subtext line: the Why line, or just the data age when there is no Why."""
    headline = build_headline(display_name, total_points, delta_points, [names[entry["Name"]] for entry in added])
    # No Why for a first message (``delta_points`` is None: nothing changed) or a Metric with no baseline.
    no_why = delta_points is None or no_baseline
    subtext = f"-# {data_age}" if no_why else build_why_line(data_age, player_deltas, names)
    return [headline, subtext]


def _swaps_and_names(
    added: list[LineupEntry], removed: list[LineupEntry], old_lineup: list[LineupEntry], new_lineup: list[LineupEntry]
) -> tuple[list[LineupEntry], list[LineupEntry], dict[str, str], dict[str, str]]:
    """The Swaps (moves excluded), the old slots, and the message's one display-name mapping."""
    old_positions, new_positions = build_position_maps(old_lineup, new_lineup)
    added, removed = filter_moved_players(added, removed, moved_names(old_positions, new_positions))
    names = display_names(entry["Name"] for entry in [*new_lineup, *removed])
    return added, removed, old_positions, names


def _build_change_sections(
    display_name: str,
    data_age: str,
    conflict_names: list[str],
    total_points: float,
    delta_points: float | None,
    metric: str,
    deltas_dict: dict[str, PlayerDeltas],
    no_baseline: bool,
    added: list[LineupEntry],
    removed: list[LineupEntry],
    old_lineup: list[LineupEntry],
    new_lineup: list[LineupEntry],
) -> list[NotificationSection]:
    added, removed, old_positions, names = _swaps_and_names(added, removed, old_lineup, new_lineup)
    header_lines = _headline_lines(
        display_name, data_age, total_points, delta_points, added, names, deltas_dict, no_baseline
    )
    if conflict_names:
        header_lines.append(f"Note: ignored overrides required for {', '.join(conflict_names)}.")
    header_lines.append("")
    sections = [NotificationSection(title=None, lines=header_lines)]

    sections.append(
        NotificationSection(
            title=None,
            lines=build_lineup_diff_table(metric, new_lineup, added, removed, old_positions, names),
            fenced=True,
            fence_language="diff",
        )
    )
    return sections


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
) -> tuple[float, float | None]:
    """The new total and its change; the change is ``None`` when there is no old lineup (first message)."""
    total_points = sum(player[metric] for player in new_lineup)
    if not old_lineup:
        return total_points, None
    return total_points, total_points - sum(player[metric] for player in old_lineup)


def _build_same_as_etr_sections(
    display_name: str, data_age: str, change: LineupChange, total_points: float, delta_points: float | None
) -> list[NotificationSection]:
    added, _removed, _old_positions, names = _swaps_and_names(
        change["added"], change["removed"], change.get("old_lineup", []), change.get("new_lineup", [])
    )
    lines = _headline_lines(
        display_name,
        data_age,
        total_points,
        delta_points,
        added,
        names,
        change.get("player_deltas", {}),
        bool(change.get("no_baseline")),
    )
    lines.append("Note: ETR/FL averaged lineup is the same as ETR (players + salary).")
    return [NotificationSection(title=None, lines=lines)]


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
    same_as_etr = bool(change.get("same_as_etr"))
    new_lineup = change.get("new_lineup", [])
    old_lineup = change.get("old_lineup", [])
    display_name = display_name_for_key(metric)

    total_points, delta_points = _compute_totals(new_lineup, old_lineup, metric)
    if same_as_etr:
        sections = _build_same_as_etr_sections(display_name, data_age, change, total_points, delta_points)
    else:
        deltas_dict = change.get("player_deltas", {})
        conflict_names = [short_name(name) for name in final_conflicts if name]
        sections = _build_change_sections(
            display_name,
            data_age,
            conflict_names,
            total_points,
            delta_points,
            metric,
            deltas_dict,
            bool(change.get("no_baseline")),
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
