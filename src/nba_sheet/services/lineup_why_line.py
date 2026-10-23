"""The lineup notification Why line: the ``-#`` subtext under the headline that says why the Opto changed."""

from __future__ import annotations

from nba_sheet.services.lineup_notification_rendering import display_width, signed
from nba_sheet.services.types import PlayerDeltas

WHY_MAX_DELTAS = 3
"""At most this many Player deltas are shown, biggest first."""

WHY_MAX_WIDTH = 60
"""Columns the Why text (after ``-# ``) may use before further deltas are left out.

Checked on a phone: a 71-column line wrapped, a 58-column one fit.
"""

NO_MOVES = "re-optimized (no projection moves among swaps)"


def _delta_text(name: str, points: float, minutes: float | None) -> str:
    """``Jerome +4.1 (+4 min)``; the minutes part only when the minutes moved."""
    text = f"{name} {signed(points, '.1f')}"
    if minutes is not None:
        text = f"{text} ({signed(minutes, 'g')} min)"
    return text


def _why_text(parts: list[str], data_age: str) -> str:
    return f"Why: {' · '.join([*parts, data_age])}"


def why_parts(data_age: str, player_deltas: dict[str, PlayerDeltas], names: dict[str, str]) -> list[str]:
    """The Why line's shown parts before the data age: ``["Jerome +4.1 (+4 min)", "Barrett −0.6"]``.

    ``names`` maps every player in the message (came in, went out or stayed) to their display name.
    Their Player deltas are ranked by the size of the points change, ties by display name; at most
    ``WHY_MAX_DELTAS`` are shown, fewer when the text with ``data_age`` would pass ``WHY_MAX_WIDTH``.
    A player with no points delta (unchanged or no baseline) is not shown; with none, it's ``NO_MOVES``.
    """
    moved = [
        (abs(delta.points), names[name], _delta_text(names[name], delta.points, delta.minutes))
        for name, delta in ((name, player_deltas.get(name, PlayerDeltas())) for name in names)
        if delta.points is not None
    ]
    if not moved:
        return [NO_MOVES]
    moved.sort(key=lambda item: (-item[0], item[1]))
    shown: list[str] = []
    for _size, _name, text in moved[:WHY_MAX_DELTAS]:
        if shown and display_width(_why_text([*shown, text], data_age)) > WHY_MAX_WIDTH:
            break
        shown.append(text)
    return shown


def build_why_line(data_age: str, player_deltas: dict[str, PlayerDeltas], names: dict[str, str]) -> str:
    """``-# Why: Jerome +4.1 (+4 min) · Barrett −0.6 · ETR 1m``: ``why_parts``, then the data age."""
    return f"-# {_why_text(why_parts(data_age, player_deltas, names), data_age)}"
