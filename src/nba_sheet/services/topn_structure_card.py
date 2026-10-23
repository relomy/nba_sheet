"""The Top-N structure card: one Discord Components V2 container for a Top-N notification.

The card and the stage 1 text fallback are built from the same ``TopNPieces``, so they can't drift.
The container stands alone, so a caller can send it by itself or beside another container.
"""

from __future__ import annotations

from dataclasses import dataclass

from nba_sheet.services.discord_notification_builder import NotificationSection, render_sectioned_discord_notification

BLURPLE = 0x5865F2

_TEXT_DISPLAY = 10
_CONTAINER = 17


@dataclass(frozen=True)
class TierEntry:
    """A shown player: ``arrow`` is ``▲``/``▼`` and ``was`` the earlier tier's label when the tier changed."""

    name: str
    arrow: str = ""
    was: str = ""


@dataclass(frozen=True)
class TierPiece:
    """One non-empty tier: its label (``Core``), the shown players, and how many more were left out."""

    label: str
    entries: list[TierEntry]
    omitted: int = 0


@dataclass(frozen=True)
class TopNPieces:
    """One Top-N notification, rendered once into the pieces both the card and its text use.

    ``mover_rows`` are the movers block's rows, ``(+N tied)`` note included; empty when there are none.
    """

    header: str
    tiers: list[TierPiece]
    mover_rows: list[str]


def _entry_text(entry: TierEntry) -> str:
    return f"{entry.name} {entry.arrow} was {entry.was}" if entry.arrow else entry.name


def _tier_line(tier: TierPiece) -> str:
    items = [_entry_text(entry) for entry in tier.entries]
    if tier.omitted:
        items.append(f"+{tier.omitted} more")
    return f"**{tier.label}** {' · '.join(items)}"


def build_topn_card(pieces: TopNPieces) -> dict:
    """The Top-N container: blurple accent, header and tiers, then the movers block."""
    head = [f"### {pieces.header}", *(_tier_line(tier) for tier in pieces.tiers)]
    components = [_text("\n".join(head))]
    if pieces.mover_rows:
        movers = render_sectioned_discord_notification(
            [NotificationSection(None, pieces.mover_rows, fenced=True, fence_language="diff")]
        )
        components.append(_text(movers))
    return {"type": _CONTAINER, "accent_color": BLURPLE, "components": components}


def _text(content: str) -> dict:
    return {"type": _TEXT_DISPLAY, "content": content}


__all__ = ["BLURPLE", "TierEntry", "TierPiece", "TopNPieces", "build_topn_card"]
