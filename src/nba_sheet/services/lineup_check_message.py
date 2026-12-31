"""The Lineup check's three messages, each as a Components V2 card and as the same text.

Neither uses a code block, so every line wraps to a phone's width. Times are US Eastern.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from nba_sheet.services.discord_notification_builder import NotificationSection, render_sectioned_discord_notification
from nba_sheet.services.etr_alerts import format_et
from nba_sheet.services.etr_outcome import LastEtrCheck
from nba_sheet.services.lineup_card import GREEN, GREY, RED, dashboard_button

_TEXT_DISPLAY = 10
_CONTAINER = 17


@dataclass(frozen=True)
class LineupCheckMessage:
    text: str
    container: dict


def _clock_time(moment: datetime) -> str:
    return format_et(moment).removesuffix(" ET")


def _message(accent: int, title: str, lines: list[str], dashboard_url: str) -> LineupCheckMessage:
    text = render_sectioned_discord_notification([NotificationSection(None, [f"**{title}**", *lines])])
    components = [{"type": _TEXT_DISPLAY, "content": text}, *dashboard_button(dashboard_url)]
    return LineupCheckMessage(text, {"type": _CONTAINER, "accent_color": accent, "components": components})


def _footer(updated_at: datetime | None, etr_check: LastEtrCheck | None) -> list[str]:
    """When the projections were updated, then a warning if a newer set could not be looked for."""
    lines = [f"*Projections updated {_clock_time(updated_at)}*"] if updated_at else []
    # With no successful check at all, the out-of-date message goes out instead of one with this footer.
    if etr_check is not None and etr_check.missed and etr_check.succeeded_at:
        lines.append(f"⚠️ *Couldn't check for newer projections since {_clock_time(etr_check.succeeded_at)}*")
    return lines


def unchanged_message(
    *,
    first_game: datetime,
    total: float,
    names: list[str],
    changed_at: datetime | None,
    updated_at: datetime | None,
    etr_check: LastEtrCheck | None,
    dashboard_url: str,
) -> LineupCheckMessage:
    """``changed_at`` is when the lineup's players last changed today; without it no time is claimed."""
    since = f" since {_clock_time(changed_at)}" if changed_at else ""
    lines = [f"First game {format_et(first_game)} · {total:.1f} points", ", ".join(names)]
    lines.extend(_footer(updated_at, etr_check))
    return _message(GREEN, f"✅ Lineup check: no changes{since}", lines, dashboard_url)


def swaps_message(
    *,
    first_game: datetime,
    total: float,
    names_out: list[str],
    names_in: list[str],
    updated_at: datetime | None,
    etr_check: LastEtrCheck | None,
    dashboard_url: str,
) -> LineupCheckMessage:
    swaps = f"{len(names_in)} swap{'' if len(names_in) == 1 else 's'}"
    lines = [
        f"First game {format_et(first_game)} · {total:.1f} points",
        f"**Out:** {', '.join(names_out)}",
        f"**In:** {', '.join(names_in)}",
    ]
    lines.extend(_footer(updated_at, etr_check))
    return _message(GREY, f"🔄 Lineup check: {swaps} just now", lines, dashboard_url)


def out_of_date_message(*, first_game: datetime, updated_at: datetime | None, dashboard_url: str) -> LineupCheckMessage:
    updated = f" · last updated {_clock_time(updated_at)}" if updated_at else ""
    lines = [f"First game {format_et(first_game)}{updated}", "Check for late news before you lock your lineup."]
    return _message(RED, "⚠️ Lineup check: projections may be out of date", lines, dashboard_url)
