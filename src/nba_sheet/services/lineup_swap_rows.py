"""The lineup card's Swap-in rows: who came in, why, and who they replaced."""

from __future__ import annotations

from dataclasses import dataclass

from nba_sheet.services.lineup_diff_table import REBUILD_MIN_SWAPS
from nba_sheet.services.lineup_notification_rendering import short_position, signed, team_initials
from nba_sheet.services.types import LineupEntry, PlayerDeltas

ESPN_LOGO_URL = "https://a.espncdn.com/i/teamlogos/nba/500/{code}.png"

# The 24 of the 30 NBA teams whose roster code, lowercased, is their ESPN logo code.
_SAME_CODES = "ATL BOS BKN CHA CHI CLE DAL DEN DET HOU IND LAC LAL MEM MIA MIL MIN OKC ORL PHI PHX POR SAC TOR".split()

# Every roster code with a logo, NBA-style and DK-style, mapped to its ESPN logo code.
_ESPN_CODES = {
    **{code: code.lower() for code in _SAME_CODES},
    "GSW": "gs",
    "GS": "gs",
    "NOP": "no",
    "NO": "no",
    "SAS": "sa",
    "SA": "sa",
    "NYK": "ny",
    "NY": "ny",
    "WAS": "wsh",
    "UTA": "utah",
    "UTAH": "utah",
    "PHO": "phx",
    "BRK": "bkn",
}


@dataclass(frozen=True)
class SwapRow:
    """One Swap-in: ``title`` is ``**+ Barrett** · TOR SG``, ``detail`` the reason it came in.

    ``team`` is the roster team code and ``logo_url`` its ESPN logo, ``None`` for an unknown team.
    """

    title: str
    detail: str
    team: str
    logo_url: str | None


def _team_code(team: str | None) -> str:
    """The roster team code: a short code as given (``GS``, ``UTAH``), else the initials of a team name."""
    raw = (team or "").strip()
    return raw.upper() if raw.isalpha() and len(raw) <= 4 else team_initials(team)


def espn_logo_url(team: str) -> str | None:
    """The ESPN logo for an NBA team's roster code, ``None`` for no team or an unknown code."""
    code = _ESPN_CODES.get(team.upper())
    return ESPN_LOGO_URL.format(code=code) if code else None


def _delta_text(name: str, deltas: PlayerDeltas) -> str:
    return name if deltas.points is None else f"{name} {signed(deltas.points, '.1f')}"


def _detail(entry_deltas: PlayerDeltas, replaced: str | None, replaced_deltas: PlayerDeltas) -> str:
    parts: list[str] = []
    if entry_deltas.points is not None:
        parts.append(f"{signed(entry_deltas.points, '.1f')} pts")
    if entry_deltas.minutes is not None and entry_deltas.minutes_before is not None:
        parts.append(f"{entry_deltas.minutes_before:g}→{entry_deltas.minutes_now:g} min")
    if replaced is not None:
        parts.append(f"for {_delta_text(replaced, replaced_deltas)}")
    return " · ".join(parts)


def build_swap_rows(
    added: list[LineupEntry],
    old_lineup: list[LineupEntry],
    player_deltas: dict[str, PlayerDeltas],
    names: dict[str, str],
) -> list[SwapRow]:
    """A row per Swap-in; the player replaced is whoever held its slot in the old Opto."""
    old_by_slot = {entry.get("Position"): entry["Name"] for entry in old_lineup}
    rows: list[SwapRow] = []
    for entry in added:
        deltas = player_deltas.get(entry["Name"], PlayerDeltas())
        replaced = old_by_slot.get(entry.get("Position"))
        replaced_deltas = player_deltas.get(replaced, PlayerDeltas()) if replaced else PlayerDeltas()
        team = _team_code(entry.get("Team"))
        slot = short_position(entry.get("Position", ""))
        rows.append(
            SwapRow(
                title=f"**+ {names[entry['Name']]}** · {' '.join(part for part in (team, slot) if part)}",
                detail=_detail(deltas, names[replaced] if replaced else None, replaced_deltas),
                team=team,
                logo_url=espn_logo_url(team),
            )
        )
    return rows


def swap_rows_shown(
    added: list[LineupEntry],
    removed: list[LineupEntry],
    player_deltas: dict[str, PlayerDeltas],
    *,
    sendable: bool,
) -> bool:
    """Rows replace the Why line unless it is a Rebuild, or no swapped player's projection moved.

    ``sendable`` is false for a card that never has rows (no baseline, same as ETR, DEBUG).
    """
    if not sendable or len(added) >= REBUILD_MIN_SWAPS:
        return False
    swapped = (entry["Name"] for entry in [*added, *removed])
    return any(player_deltas.get(name, PlayerDeltas()).points is not None for name in swapped)
