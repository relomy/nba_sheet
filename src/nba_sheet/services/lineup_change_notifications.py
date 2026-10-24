from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from nba_sheet.services.discord_notification_builder import (
    MOBILE_LINE_WIDTH,
    NotificationSection,
    render_sectioned_discord_notification,
)
from nba_sheet.services.lineup_card import LineupPieces, build_lineup_card
from nba_sheet.services.lineup_diff_table import build_lineup_diff_table
from nba_sheet.services.lineup_headline import build_headline, is_alert
from nba_sheet.services.lineup_notification_derivation import (
    build_position_maps,
    filter_moved_players,
    moved_names,
)
from nba_sheet.services.lineup_notification_rendering import (
    display_names,
    display_width,
    fit_name_column,
    format_relative_age,
    pad_display,
    short_position,
    signed,
    team_initials,
    truncate_display,
)
from nba_sheet.services.lineup_why_line import build_why_line, why_parts
from nba_sheet.services.metrics import AVERAGED, ETR, FL, display_name_for_key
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


def _subtext(
    data_age: str,
    delta_points: float | None,
    names: dict[str, str],
    player_deltas: dict[str, PlayerDeltas],
    no_baseline: bool,
    swaps_explained: bool,
) -> tuple[str, list[str] | None]:
    """The ``-#`` subtext line under the headline, and the Why parts it shows (``None`` with no Why).

    There is no Why for a first message (``delta_points`` is None: nothing changed), a Metric with
    no baseline, or Swaps explained in the ledger; the subtext is then just the data age.
    """
    if delta_points is None or no_baseline or swaps_explained:
        return f"-# {data_age}", None
    return build_why_line(data_age, player_deltas, names), why_parts(data_age, player_deltas, names)


_Swaps = tuple[list[LineupEntry], list[LineupEntry], dict[str, str], dict[str, str]]


def _swaps_and_names(
    added: list[LineupEntry],
    removed: list[LineupEntry],
    old_lineup: list[LineupEntry],
    new_lineup: list[LineupEntry],
    other_names: list[str],
) -> _Swaps:
    """The Swaps (moves excluded), the old slots, and the message's one display-name mapping.

    The mapping covers the new lineup, the removed players and ``other_names`` (required, ignored and
    conflicting players), so a player's name is the same everywhere in the message.
    """
    old_positions, new_positions = build_position_maps(old_lineup, new_lineup)
    added, removed = filter_moved_players(added, removed, moved_names(old_positions, new_positions))
    names = display_names([*(entry["Name"] for entry in [*new_lineup, *removed]), *other_names])
    return added, removed, old_positions, names


def _player_team(name: str, new_lineup: list[LineupEntry]) -> str:
    for entry in new_lineup:
        if entry.get("Name") == name:
            return team_initials(entry.get("Team"))
    return ""


def _build_required_players_section(
    filtered_required_players: list[str], new_lineup: list[LineupEntry], names: dict[str, str]
) -> NotificationSection | None:
    required_rows = [(names[player], _player_team(player, new_lineup)) for player in filtered_required_players]
    if not required_rows:
        return None
    name_width = max(display_width(n) for n, _ in required_rows)
    required_lines = [f"{pad_display(name, name_width)}  {team}".rstrip() for name, team in required_rows]
    return NotificationSection(title="Required players:", lines=required_lines, fenced=True)


def _build_ignored_players_section(
    ignored_players: list[str], new_lineup: list[LineupEntry], names: dict[str, str]
) -> NotificationSection | None:
    in_lineup_rows: list[tuple[str, str]] = []
    other_rows: list[tuple[str, str]] = []
    for player in ignored_players:
        row = (names[player], _player_team(player, new_lineup))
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


def _player_sections(
    filtered_required_players: list[str],
    ignored_players: list[str],
    new_lineup: list[LineupEntry],
    names: dict[str, str],
) -> str | None:
    """The rendered Required players and Ignored players blocks, ``None`` when both are empty."""
    sections = [
        section
        for section in (
            _build_required_players_section(filtered_required_players, new_lineup, names),
            _build_ignored_players_section(ignored_players, new_lineup, names),
        )
        if section is not None
    ]
    return render_sectioned_discord_notification(sections) if sections else None


@dataclass(frozen=True)
class _Context:
    """This run's inputs every lineup notification shares."""

    data_age: str
    now: datetime | None
    data_updated: dict[str, list[tuple[str, datetime | None]]]
    final_conflicts: list[str]
    filtered_required_players: list[str]
    ignored_players: list[str]


def _data_updated(
    etr_last_updated: datetime | None, flabs_last_updated: datetime | None
) -> dict[str, list[tuple[str, datetime | None]]]:
    """Each Metric's data-age sources for its card: ETR's, FL's, and both for Averaged."""
    etr, fl = ("ETR", etr_last_updated), ("FL", flabs_last_updated)
    return {ETR.key: [etr], FL.key: [fl], AVERAGED.key: [etr, fl]}


def _rendered_diff_table(
    metric: str,
    new_lineup: list[LineupEntry],
    swaps: _Swaps,
) -> str:
    added, removed, old_positions, names = swaps
    table = build_lineup_diff_table(metric, new_lineup, added, removed, old_positions, names)
    return render_sectioned_discord_notification(
        [NotificationSection(title=None, lines=table, fenced=True, fence_language="diff")]
    )


def _tipoff_seconds(entry: LineupEntry) -> int | None:
    try:
        return int(str(entry.get("TipoffSortKey") or ""))
    except ValueError:
        return None


def _next_lock(
    new_lineup: list[LineupEntry], names: dict[str, str], now: datetime | None
) -> tuple[int, list[str]] | None:
    """The earliest Lock still ahead of ``now`` among the Opto's players, with every player who has it."""
    if now is None:
        return None
    ahead = [
        (tip, entry) for entry in new_lineup if (tip := _tipoff_seconds(entry)) is not None and tip > now.timestamp()
    ]
    if not ahead:
        return None
    lock_at = min(tip for tip, _ in ahead)
    return lock_at, [names[entry["Name"]] for tip, entry in ahead if tip == lock_at]


def _conflict_note(conflicts: list[str], names: dict[str, str]) -> str | None:
    if not conflicts:
        return None
    return f"Note: ignored overrides required for {', '.join(names[name] for name in conflicts)}."


def _player_lists(change: LineupChange, context: _Context) -> tuple[list[str], list[str], list[str]]:
    """The required, ignored and conflicting players the message shows; a same-as-ETR message shows none."""
    if change.get("same_as_etr"):
        return [], [], []
    conflicts = [name for name in context.final_conflicts if name]
    return context.filtered_required_players, context.ignored_players, conflicts


def _ledger_names(prefix: str, entries: list[LineupEntry], names: dict[str, str]) -> list[str]:
    lines: list[str] = []
    current = prefix
    for entry in entries:
        name = truncate_display(names[entry["Name"]], MOBILE_LINE_WIDTH - display_width(prefix))
        candidate = f"{current} · {name}" if current != prefix else prefix + name
        if display_width(candidate) > MOBILE_LINE_WIDTH:
            lines.append(current)
            candidate = prefix + name
        current = candidate
    if current != prefix:
        lines.append(current)
    return lines


def _player_delta_text(delta: PlayerDeltas) -> str:
    points = signed(delta.points, ".1f") if delta.points is not None else ""
    minutes = f"{signed(delta.minutes, 'g')} min" if delta.minutes is not None else ""
    return f"{points} ({minutes})" if points and minutes else points or minutes


def _ledger_player_deltas(
    prefix: str, entries: list[LineupEntry], names: dict[str, str], player_deltas: dict[str, PlayerDeltas]
) -> list[str]:
    rows: list[tuple[str, str, str]] = []
    for entry in entries:
        detail = _player_delta_text(player_deltas.get(entry["Name"], PlayerDeltas()))
        if detail:
            rows.append((prefix, names[entry["Name"]], f" {detail}"))
    return fit_name_column(rows)


def _change_ledger(change: LineupChange, swaps: _Swaps) -> str | None:
    """One shared roster ledger; only an old Opto provides a comparison, regardless of Player deltas."""
    if not change.get("old_lineup") or change.get("same_as_etr"):
        return None
    added, removed, old_positions, names = swaps
    lines = [
        *_ledger_names("+ IN  ", added, names),
        *_ledger_player_deltas("+     ", added, names, change.get("player_deltas", {})),
        *_ledger_names("- OUT ", removed, names),
        *_ledger_player_deltas("-     ", removed, names, change.get("player_deltas", {})),
    ]
    new_positions = build_position_maps([], change.get("new_lineup", []))[1]
    moves = moved_names(old_positions, new_positions)
    if moves and lines:
        lines.append("")
    lines.extend(
        fit_name_column(
            [
                (
                    "↻ MOVE " if index == 0 else "       ",
                    names[name],
                    f" {short_position(old_positions[name])} → {short_position(new_positions[name])}",
                )
                for index, name in enumerate(moves)
            ]
        )
    )
    if not lines:
        return None
    return render_sectioned_discord_notification(
        [NotificationSection(title=None, lines=lines, fenced=True, fence_language="diff")]
    )


def _build_pieces(change: LineupChange, context: _Context, debug_note: str | None) -> LineupPieces:
    metric = change["metric"]
    new_lineup = change.get("new_lineup", [])
    old_lineup = change.get("old_lineup", [])
    same_as_etr = bool(change.get("same_as_etr"))
    required, ignored, conflicts = _player_lists(change, context)
    swaps = _swaps_and_names(
        change["added"], change["removed"], old_lineup, new_lineup, [*required, *ignored, *conflicts]
    )
    added, names = swaps[0], swaps[3]
    player_deltas = change.get("player_deltas", {})
    display_name = display_name_for_key(metric)
    total_points, delta_points = _compute_totals(new_lineup, old_lineup, metric)
    no_baseline = bool(change.get("no_baseline"))
    move_count = len(moved_names(*build_position_maps(old_lineup, new_lineup)))
    swaps_explained = (
        any(_player_delta_text(player_deltas.get(entry["Name"], PlayerDeltas())) for entry in [*added, *swaps[1]])
        and not same_as_etr
    )
    subtext, shown_why = _subtext(context.data_age, delta_points, names, player_deltas, no_baseline, swaps_explained)
    return LineupPieces(
        display_name=display_name,
        total_points=total_points,
        delta_points=delta_points,
        swap_count=len(added),
        move_count=move_count,
        alert=is_alert(delta_points, len(added)),
        no_baseline=no_baseline,
        headline=build_headline(display_name, total_points, delta_points, len(added), move_count),
        subtext=subtext,
        why_parts=shown_why,
        change_ledger=_change_ledger(change, swaps),
        data_updated=context.data_updated.get(metric, []),
        debug_note=debug_note,
        same_as_etr_note=_SAME_AS_ETR_NOTE if same_as_etr else None,
        conflict_note=_conflict_note(conflicts, names),
        diff_table=None if same_as_etr else _rendered_diff_table(metric, new_lineup, swaps),
        player_sections=_player_sections(required, ignored, new_lineup, names),
        next_lock=_next_lock(new_lineup, names, context.now),
    )


_SAME_AS_ETR_NOTE = "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."


def _lineup_text(pieces: LineupPieces) -> str:
    """The text fallback: headline and subtext, full lineup, ledger, then the player blocks."""
    header = [pieces.headline, pieces.subtext]
    header.extend(filter(None, (pieces.same_as_etr_note, pieces.conflict_note)))
    blocks = [render_sectioned_discord_notification([NotificationSection(title=None, lines=header)])]
    if pieces.diff_table:
        blocks.append(pieces.diff_table)
    if pieces.change_ledger:
        blocks.extend(["───", pieces.change_ledger])
    if pieces.player_sections:
        blocks.append(pieces.player_sections)
    text = "\n".join(blocks)
    return f"{pieces.debug_note}\n\n{text}" if pieces.debug_note else text


@dataclass(frozen=True)
class LineupNotification:
    """One Metric's lineup notification: the Components V2 container and its stage 1 text fallback."""

    text: str
    container: dict


def _context(
    required_players: list[str] | None,
    ignored_players: list[str] | None,
    constraint_conflicts: list[str] | None,
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    flabs_status: str,
    now: datetime | None,
) -> _Context:
    ignored = list(ignored_players or [])
    filtered_required_players, final_conflicts = _resolve_conflicts(
        list(required_players or []), ignored, constraint_conflicts
    )
    return _Context(
        data_age=_compute_data_age(etr_last_updated, flabs_last_updated, flabs_status, now),
        now=now,
        data_updated=_data_updated(etr_last_updated, flabs_last_updated),
        final_conflicts=final_conflicts,
        filtered_required_players=filtered_required_players,
        ignored_players=ignored,
    )


def render_lineup_notification(
    change: LineupChange,
    *,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    flabs_status: str,
    now: datetime,
    sheet_url: str,
    debug_note: str | None = None,
) -> LineupNotification:
    """Render ``change`` once into its card and its stage 1 text; ``debug_note`` heads both."""
    context = _context(
        required_players, ignored_players, constraint_conflicts, etr_last_updated, flabs_last_updated, flabs_status, now
    )
    pieces = _build_pieces(change, context, debug_note)
    return LineupNotification(text=_lineup_text(pieces), container=build_lineup_card(pieces, sheet_url=sheet_url))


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
    """The stage 1 text of each change's lineup notification."""
    context = _context(
        required_players, ignored_players, constraint_conflicts, etr_last_updated, flabs_last_updated, flabs_status, now
    )
    return [_lineup_text(_build_pieces(change, context, None)) for change in changes]
