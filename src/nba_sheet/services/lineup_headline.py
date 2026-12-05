"""The lineup notification headline: the first line, readable in a phone's push preview."""

from __future__ import annotations

from nba_sheet.services.lineup_notification_rendering import signed
from nba_sheet.services.opto_comparison import OptoComparison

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


def is_alert(comparison: OptoComparison) -> bool:
    """A Rebuild, or a total change of at least ``ALERT_MIN_DELTA``, raises 🚨; a first message never does."""
    if comparison.total_change is None:
        return False
    return comparison.is_rebuild or abs(round(comparison.total_change, 1)) >= ALERT_MIN_DELTA


def build_headline(display_name: str, comparison: OptoComparison) -> str:
    """The shared Opto label and counts, total change and existing alert in the push preview."""
    total_points, delta_points = comparison.total, comparison.total_change
    label = opto_label(display_name, delta_points, len(comparison.swaps_in), len(comparison.moves))
    if delta_points is None:
        return f"{label} {total_points:.1f}"
    delta = round(delta_points, 1)
    head = f"{label} {'↗' if delta >= 0 else '↘'} {total_points:.1f} ({signed(delta, '.1f')})"
    return f"🚨 {head}" if is_alert(comparison) else head
