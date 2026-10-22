"""The lineup diff table: each player once, Swaps as ``+``/``-`` rows and moves as a ``↻<old slot>`` suffix."""

from __future__ import annotations

from dataclasses import dataclass

from nba_sheet.services.discord_notification_builder import MOBILE_LINE_WIDTH
from nba_sheet.services.lineup_notification_derivation import POSITION_ORDER
from nba_sheet.services.lineup_notification_rendering import (
    compact_tipoff,
    display_width,
    pad_display,
    short_position,
    team_initials,
    truncate_display,
)
from nba_sheet.services.types import LineupEntry

REBUILD_MIN_SWAPS = 4
"""An Opto change with at least this many Swaps (more than 3) is a Rebuild."""

OUT_LINE_WIDTH = 36
_OUT_PREFIX = "- out "
_OUT_SEPARATOR = "·"
_NO_TIP = "?"


@dataclass(frozen=True)
class _Row:
    marker: str
    entry: LineupEntry
    moved_from: str = ""


def _slot_index(entry: LineupEntry) -> int:
    position = entry.get("Position")
    return POSITION_ORDER.index(position) if position in POSITION_ORDER else len(POSITION_ORDER)


def _table_rows(
    new_lineup: list[LineupEntry],
    removed: list[LineupEntry],
    added_names: set[str],
    old_positions: dict[str, str],
) -> list[_Row]:
    """New-lineup rows in slot order, each removed player directly under the slot they left."""
    keyed: list[tuple[int, int, _Row]] = []
    for entry in new_lineup:
        name = entry["Name"]
        old_slot = old_positions.get(name, entry["Position"])
        moved_from = short_position(old_slot) if old_slot != entry["Position"] else ""
        marker = "+" if name in added_names else " "
        keyed.append((_slot_index(entry), 0, _Row(marker, entry, moved_from)))
    keyed.extend((_slot_index(entry), 1, _Row("-", entry)) for entry in removed)
    return [row for _, _, row in sorted(keyed, key=lambda item: (item[0], item[1]))]


def _salary_thousands(entry: LineupEntry) -> str:
    salary = entry.get("Salary")
    return "" if salary is None else f"{salary / 1000:.1f}"


def _row_cells(row: _Row, metric: str, names: dict[str, str]) -> dict[str, str]:
    entry = row.entry
    return {
        "pos": short_position(entry["Position"]),
        "name": names[entry["Name"]],
        "team": team_initials(entry.get("Team")),
        "tip": compact_tipoff(entry.get("Tipoff (ET)")),
        "sal": _salary_thousands(entry),
        "pts": f"{entry[metric]:.1f}",
        "suffix": f" ↻{row.moved_from}" if row.moved_from else "",
    }


def _format_rows(rows: list[_Row], metric: str, names: dict[str, str]) -> list[str]:
    cells = [_row_cells(row, metric, names) for row in rows]
    show_tip = any(cell["tip"] != _NO_TIP for cell in cells)
    width = {key: max((display_width(cell[key]) for cell in cells), default=0) for key in ("team", "tip", "sal", "pts")}
    suffix_width = max((display_width(cell["suffix"]) for cell in cells), default=0)
    tip_width = width["tip"] + 1 if show_tip else 0
    fixed_width = 7 + width["team"] + 1 + tip_width + width["sal"] + 1 + width["pts"] + suffix_width
    name_width = min(max((display_width(cell["name"]) for cell in cells), default=0), MOBILE_LINE_WIDTH - fixed_width)

    lines: list[str] = []
    for row, cell in zip(rows, cells, strict=True):
        tip = f"{pad_display(cell['tip'], width['tip'])} " if show_tip else ""
        lines.append(
            f"{row.marker} {cell['pos']:<2} {pad_display(truncate_display(cell['name'], name_width), name_width)}  "
            f"{pad_display(cell['team'], width['team'])} {tip}"
            f"{cell['sal']:>{width['sal']}} {cell['pts']:>{width['pts']}}{cell['suffix']}"
        )
    return lines


def _out_lines(removed: list[LineupEntry], names: dict[str, str]) -> list[str]:
    """Removed players' display names in slot order, packed into ``- out`` lines of at most 36 characters."""
    lines: list[str] = []
    current = ""
    for name in (names[entry["Name"]] for entry in sorted(removed, key=_slot_index)):
        candidate = f"{current}{_OUT_SEPARATOR}{name}" if current else name
        if current and display_width(_OUT_PREFIX + candidate) > OUT_LINE_WIDTH:
            lines.append(_OUT_PREFIX + current)
            candidate = name
        current = candidate
    if current:
        lines.append(_OUT_PREFIX + current)
    return lines


def build_lineup_diff_table(
    metric: str,
    new_lineup: list[LineupEntry],
    added: list[LineupEntry],
    removed: list[LineupEntry],
    old_positions: dict[str, str],
    names: dict[str, str],
) -> list[str]:
    """The diff-block lines for an Opto change.

    ``added`` and ``removed`` are the Swaps (moved players excluded); ``names`` is the message's
    one display-name mapping, covering every player in ``new_lineup`` and ``removed``. On a Rebuild the removed
    players collapse into ``- out`` lines after the table instead of per-slot ``-`` rows.
    """
    rebuild = len(added) >= REBUILD_MIN_SWAPS
    rows = _table_rows(new_lineup, [] if rebuild else removed, {entry["Name"] for entry in added}, old_positions)
    lines = _format_rows(rows, metric, names)
    if rebuild:
        lines.extend(_out_lines(removed, names))
    return lines
