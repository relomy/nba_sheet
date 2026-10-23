"""The lineup notification card: one Discord Components V2 container per Metric's lineup notification.

The card and the stage 1 text fallback are built from the same ``LineupPieces``, so they can't drift.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from nba_sheet.services.discord_notification_builder import NotificationSection, render_sectioned_discord_notification
from nba_sheet.services.lineup_notification_rendering import signed
from nba_sheet.services.lineup_swap_rows import SwapRow

GREEN = 0x57F287
RED = 0xED4245
GREY = 0x95A5A6

_ACTION_ROW = 1
_BUTTON = 2
_LINK_BUTTON_STYLE = 5
_SECTION = 9
_TEXT_DISPLAY = 10
_THUMBNAIL = 11
_CONTAINER = 17

SHEET_URL = "https://docs.google.com/spreadsheets/d/{spreadsheet_id}"


@dataclass(frozen=True)
class LineupPieces:
    """One lineup notification, rendered once into the pieces both the card and its text use.

    ``headline`` and ``subtext`` are the stage 1 text's first two lines. ``why_parts`` are the Why
    line's shown Player deltas (``None`` when the message has no Why). ``data_updated`` lists the
    Metric's data-age sources as ``(label, updated at)``; one source is shown without its label.
    ``swap_rows`` are the Swap-in rows that replace the Why line on the card (``None`` where the Why
    line stays). ``diff_table`` and ``player_sections`` are rendered blocks, ``None`` when absent.
    ``next_lock`` is the earliest Lock still ahead of the run's clock as ``(Unix seconds, display
    names)``, ``None`` when no Opto player's Lock is ahead.
    """

    display_name: str
    total_points: float
    delta_points: float | None
    swap_count: int
    move_count: int
    alert: bool
    no_baseline: bool
    headline: str
    subtext: str
    why_parts: list[str] | None
    swap_rows: list[SwapRow] | None
    data_updated: list[tuple[str, datetime | None]]
    debug_note: str | None = None
    same_as_etr_note: str | None = None
    conflict_note: str | None = None
    diff_table: str | None = None
    player_sections: str | None = None
    next_lock: tuple[int, list[str]] | None = None


def _text(lines: list[str]) -> dict:
    return {"type": _TEXT_DISPLAY, "content": render_sectioned_discord_notification([NotificationSection(None, lines)])}


def _rounded_delta(pieces: LineupPieces) -> float | None:
    if pieces.delta_points is None:
        return None
    return round(pieces.delta_points, 1) + 0.0  # + 0.0 turns -0.0 into 0.0


def _accent(pieces: LineupPieces) -> int:
    delta = _rounded_delta(pieces)
    if pieces.no_baseline or not delta:
        return GREY
    return GREEN if delta > 0 else RED


def _total_line(pieces: LineupPieces) -> str:
    """``# 282.9 ▲ +2.0``, ``# 279.2 ▼ −3.7``, ``# 282.9 +0.0``; 🚨 in front on an alert."""
    line = f"{pieces.total_points:.1f}"
    delta = _rounded_delta(pieces)
    if delta is not None:
        arrow = "▲ " if delta > 0 else "▼ " if delta < 0 else ""
        line = f"{line} {arrow}{signed(delta, '.1f')}"
    return f"# 🚨 {line}" if pieces.alert else f"# {line}"


def _count(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _name_line(pieces: LineupPieces) -> str:
    """``**ETR Opto** · 3 swaps · 2 moved``; zero counts, and counts on a first message, are left out."""
    parts = [f"**{pieces.display_name} Opto**"]
    if pieces.delta_points is not None:
        if pieces.swap_count:
            parts.append(_count(pieces.swap_count, "swap", "swaps"))
        if pieces.move_count:
            parts.append(f"{pieces.move_count} moved")
    return " · ".join(parts)


def _timestamp(updated_at: datetime | None) -> str:
    return "n/a" if updated_at is None else f"<t:{int(updated_at.timestamp())}:R>"


def _data_updated_line(pieces: LineupPieces) -> str:
    if len(pieces.data_updated) == 1:
        return f"-# data updated {_timestamp(pieces.data_updated[0][1])}"
    sources = " · ".join(f"{label} {_timestamp(updated_at)}" for label, updated_at in pieces.data_updated)
    return f"-# data updated {sources}"


def _lock_line(pieces: LineupPieces) -> list[str]:
    if pieces.next_lock is None:
        return []
    lock_at, players = pieces.next_lock
    return [f"-# {' · '.join(players)} lock <t:{lock_at}:R>"]


def _header(pieces: LineupPieces) -> dict:
    lines = [f"-# {pieces.debug_note}"] if pieces.debug_note else []
    lines.extend([_total_line(pieces), _name_line(pieces), _data_updated_line(pieces)])
    lines.extend(_lock_line(pieces))
    return _text(lines)


def _sheet_button(sheet_url: str) -> list[dict]:
    """The Sheet button, or none without a Sheet URL."""
    if not sheet_url:
        return []
    button = {"type": _BUTTON, "style": _LINK_BUTTON_STYLE, "label": "Open Sheet", "url": sheet_url}
    return [{"type": _ACTION_ROW, "components": [button]}]


def _swap_row(row: SwapRow) -> dict:
    text = _text([row.title, row.detail] if row.detail else [row.title])
    if row.logo_url is None:
        return text
    thumbnail = {"type": _THUMBNAIL, "media": {"url": row.logo_url}, "description": row.team}
    return {"type": _SECTION, "components": [text], "accessory": thumbnail}


def _body(pieces: LineupPieces) -> list[dict]:
    body: list[dict] = []
    if pieces.swap_rows:
        body.extend(_swap_row(row) for row in pieces.swap_rows)
    elif pieces.why_parts is not None:
        body.append(_text([f"-# Why: {' · '.join(pieces.why_parts)}"]))
    if pieces.same_as_etr_note:
        body.append(_text([pieces.same_as_etr_note]))
    if pieces.diff_table:
        body.append({"type": _TEXT_DISPLAY, "content": pieces.diff_table})
    after_table = [text for text in (pieces.conflict_note, pieces.player_sections) if text]
    if after_table:
        body.append({"type": _TEXT_DISPLAY, "content": "\n".join(after_table)})
    return body


def build_lineup_card(pieces: LineupPieces, *, sheet_url: str) -> dict:
    """The lineup container: accent, header, Why line, diff table, then the Sheet button.

    An empty ``sheet_url`` (no spreadsheet ID configured) leaves the button out.
    """
    return {
        "type": _CONTAINER,
        "accent_color": _accent(pieces),
        "components": [_header(pieces), *_body(pieces), *_sheet_button(sheet_url)],
    }


__all__ = ["GREEN", "GREY", "RED", "SHEET_URL", "LineupPieces", "build_lineup_card"]
