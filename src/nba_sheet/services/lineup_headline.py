"""The lineup notification headline: the first line, readable in a phone's push preview."""

from __future__ import annotations

from nba_sheet.services.lineup_diff_table import REBUILD_MIN_SWAPS
from nba_sheet.services.lineup_notification_rendering import display_width, signed

ALERT_MIN_DELTA = 5.0
"""A total change of at least this many points raises 🚨, as does a Rebuild."""

HEADLINE_MAX_WIDTH = 60
"""Columns the headline may use before further ``+Name`` entries collapse into ``+N more``."""


def _swap_names(names: list[str], head: str) -> str:
    """``+Name`` entries that fit within the headline width; the rest become ``+N more``."""
    shown: list[str] = []
    for name in names:
        if display_width(" ".join([head, *shown, f"+{name}"])) > HEADLINE_MAX_WIDTH:
            break
        shown.append(f"+{name}")
    hidden = len(names) - len(shown)
    if hidden:
        shown.append(f"+{hidden} more")
    return " ".join(shown)


def is_alert(delta_points: float | None, swap_count: int) -> bool:
    """A Rebuild, or a total change of at least ``ALERT_MIN_DELTA``, raises 🚨; a first message never does."""
    if delta_points is None:
        return False
    return swap_count >= REBUILD_MIN_SWAPS or abs(round(delta_points, 1)) >= ALERT_MIN_DELTA


def build_headline(
    display_name: str,
    total_points: float,
    delta_points: float | None,
    swap_names: list[str],
) -> str:
    """``**ETR** ↗ 282.9 (+2.0) · +Schroder +Barrett``; a Rebuild gives ``🚨 … · rebuild · 8 swaps``.

    ``delta_points`` is ``None`` for a first message with no old lineup: that is not a Rebuild, so
    the headline is just the metric and total. ``swap_names`` are the Swaps' display names, in order.
    """
    if delta_points is None:
        return f"**{display_name}** {total_points:.1f}"
    delta = round(delta_points, 1)
    rebuild = len(swap_names) >= REBUILD_MIN_SWAPS
    head = f"**{display_name}** {'↗' if delta >= 0 else '↘'} {total_points:.1f} ({signed(delta, '.1f')})"
    if rebuild:
        head = f"{head} · rebuild · {len(swap_names)} swaps"
    elif swap_names:
        head = f"{head} · {_swap_names(swap_names, head + ' ·')}"
    return f"🚨 {head}" if is_alert(delta_points, len(swap_names)) else head
