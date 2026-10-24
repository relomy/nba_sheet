"""The lineup notification headline: the first line, readable in a phone's push preview."""

from __future__ import annotations

from nba_sheet.services.lineup_diff_table import REBUILD_MIN_SWAPS
from nba_sheet.services.lineup_notification_rendering import signed

ALERT_MIN_DELTA = 5.0
"""A total change of at least this many points raises 🚨, as does a Rebuild."""


def opto_label(display_name: str, delta_points: float | None, swap_count: int, move_count: int) -> str:
    """The Metric's Opto label, with nonzero counts only when there is an old Opto."""
    parts = [f"**{display_name} Opto**"]
    if delta_points is not None:
        for count, noun in ((swap_count, "swap"), (move_count, "move")):
            if count:
                parts.append(f"{count} {noun}{'s' if count != 1 else ''}")
    return " · ".join(parts)


def is_alert(delta_points: float | None, swap_count: int) -> bool:
    """A Rebuild, or a total change of at least ``ALERT_MIN_DELTA``, raises 🚨; a first message never does."""
    if delta_points is None:
        return False
    return swap_count >= REBUILD_MIN_SWAPS or abs(round(delta_points, 1)) >= ALERT_MIN_DELTA


def build_headline(
    display_name: str,
    total_points: float,
    delta_points: float | None,
    swap_count: int,
    move_count: int,
) -> str:
    """The shared Opto label and counts, total change and existing alert in the push preview."""
    label = opto_label(display_name, delta_points, swap_count, move_count)
    if delta_points is None:
        return f"{label} {total_points:.1f}"
    delta = round(delta_points, 1)
    head = f"{label} {'↗' if delta >= 0 else '↘'} {total_points:.1f} ({signed(delta, '.1f')})"
    return f"🚨 {head}" if is_alert(delta_points, swap_count) else head
