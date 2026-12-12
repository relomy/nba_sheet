"""The lineup diff table: each player once, Swaps as ``+``/``-`` rows and moves as a ``↻<old slot>`` suffix."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from nba_sheet.services.lineup_notification_rendering import (
    compact_tipoff,
    display_width,
    fit_name_column,
    pad_display,
    short_position,
    team_initials,
    truncate_display,
)
from nba_sheet.services.opto_comparison import OptoComparison
from nba_sheet.services.types import LineupEntry

POSITION_ORDER = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]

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


def _new_opto_rows(comparison: OptoComparison) -> list[_Row]:
    """The new Opto's rows in slot order: ``+`` for a Swap in, the slot it left for a Move."""
    moved_from = {move.name: short_position(move.from_slot) for move in comparison.moves}
    added_names = {entry["Name"] for entry in comparison.swaps_in}
    rows = [
        _Row("+" if entry["Name"] in added_names else " ", entry, moved_from.get(entry["Name"], ""))
        for entry in comparison.new_players
    ]
    return sorted(rows, key=lambda row: _slot_index(row.entry))


def _table_rows(comparison: OptoComparison) -> list[_Row]:
    """New-Opto rows in slot order, then the Swaps out ordered by the slot they left (none on a Rebuild)."""
    removed = [] if comparison.is_rebuild else comparison.swaps_out
    return _new_opto_rows(comparison) + [_Row("-", entry) for entry in sorted(removed, key=_slot_index)]


def _salary_thousands(entry: LineupEntry) -> str:
    salary = entry.get("Salary")
    return "" if salary is None else f"{salary / 1000:.1f}"


def _row_cells(row: _Row, metric: str, names: dict[str, str]) -> dict[str, str]:
    entry = row.entry
    fields: Mapping[str, object] = dict(entry)  # the points key is named by the metric
    return {
        "pos": short_position(entry["Position"]),
        "name": names[entry["Name"]],
        "team": team_initials(entry.get("Team")),
        "tip": compact_tipoff(entry.get("Tipoff (ET)")),
        "sal": _salary_thousands(entry),
        "pts": f"{fields[metric]:.1f}",
        "suffix": f" ↻{row.moved_from}" if row.moved_from else "",
    }


_COLUMN_HEADERS = {"pos": "POS", "name": "PLAYER", "team": "TM", "tip": "TIP", "sal": "SAL", "pts": "PTS", "suffix": ""}


def _column_widths(cells: list[dict[str, str]]) -> dict[str, int]:
    """Reserve enough room for each column's label as well as its player values."""
    return {
        key: max(display_width(_COLUMN_HEADERS[key]), *(display_width(cell[key]) for cell in cells))
        for key in ("team", "tip", "sal", "pts")
    }


def _format_rows(rows: list[_Row], metric: str, names: dict[str, str]) -> list[str]:
    if not rows:
        return []
    cells = [_row_cells(row, metric, names) for row in rows]
    show_tip = any(cell["tip"] != _NO_TIP for cell in cells)
    width = _column_widths(cells)
    table = [(" ", _COLUMN_HEADERS), *((row.marker, cell) for row, cell in zip(rows, cells, strict=True))]
    return fit_name_column(
        [
            (
                f"{marker} {cell['pos']:<3} ",
                cell["name"],
                (
                    f"  {pad_display(cell['team'], width['team'])} "
                    f"{pad_display(cell['tip'], width['tip']) + ' ' if show_tip else ''}"
                    f"{cell['sal']:>{width['sal']}} {cell['pts']:>{width['pts']}}{cell['suffix']}"
                ),
            )
            for marker, cell in table
        ]
    )


def _out_lines(removed: list[LineupEntry], names: dict[str, str]) -> list[str]:
    """Removed players' display names in slot order, packed into ``- out`` lines of at most 36 columns."""
    lines: list[str] = []
    current = ""
    for name in (names[entry["Name"]] for entry in sorted(removed, key=_slot_index)):
        name = truncate_display(name, OUT_LINE_WIDTH - display_width(_OUT_PREFIX))
        candidate = f"{current}{_OUT_SEPARATOR}{name}" if current else name
        if current and display_width(_OUT_PREFIX + candidate) > OUT_LINE_WIDTH:
            lines.append(_OUT_PREFIX + current)
            candidate = name
        current = candidate
    if current:
        lines.append(_OUT_PREFIX + current)
    return lines


def _with_separator(lines: list[str], tail_rows: int, has_removed: bool) -> list[str]:
    """Blank line before the removed rows that end ``lines`` (or after all of it when ``tail_rows`` is 0)."""
    if not (has_removed and lines):
        return lines
    split = len(lines) - tail_rows
    return [*lines[:split], "", *lines[split:]]


def build_lineup_diff_table(metric: str, comparison: OptoComparison, names: dict[str, str]) -> list[str]:
    """The diff-block lines for an Opto change.

    ``names`` is the message's one display-name mapping, covering every player in the new Opto and every
    Swap out. On a Rebuild the outgoing players collapse into ``- out`` lines after the table instead of
    per-slot ``-`` rows.
    """
    rebuild, removed = comparison.is_rebuild, comparison.swaps_out
    lines = _format_rows(_table_rows(comparison), metric, names)
    lines = _with_separator(lines, 0 if rebuild else len(removed), bool(removed))
    return [*lines, *_out_lines(removed, names)] if rebuild else lines
