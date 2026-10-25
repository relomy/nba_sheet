"""Top-N structure notification rendering: tier lines, mover rows and lineup-count squares."""

from __future__ import annotations

from dataclasses import dataclass

from nba_sheet.services.discord_notification_builder import (
    MOBILE_LINE_WIDTH,
    NotificationSection,
    render_full_block_discord_notification,
)
from nba_sheet.services.lineup_notification_rendering import (
    display_names,
    display_width,
    fit_name_column,
    last_name,
    short_position,
    team_initials,
)
from nba_sheet.services.topn_structure_card import TierEntry, TierPiece, TopNPieces, build_topn_card
from nba_sheet.services.types import EtrExposureRow, TopNExposureMove, TopNStructureDiff, TopNStructureSnapshot


@dataclass(frozen=True)
class TopNNotification:
    """A Top-N notification rendered both ways: the stage 1 ``text`` and the Components V2 ``container``."""

    text: str
    container: dict


_TIER_CORE = 0
_TIER_MUST = 1
_TIER_POOL = 2
_TIER_OUT = 3


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value.strip()))
        except ValueError:
            return default
    return default


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def _tier_for_appearances(*, appearances: int, requested_count: int, must_have_min_appearances: int) -> int:
    if appearances == requested_count:
        return _TIER_CORE
    if must_have_min_appearances <= appearances < requested_count:
        return _TIER_MUST
    if 2 <= appearances < must_have_min_appearances:
        return _TIER_POOL
    return _TIER_OUT


def _exposure_row_by_name(snapshot: TopNStructureSnapshot, player_name: str) -> EtrExposureRow | None:
    for row in snapshot.get("exposures", []):
        name = str(row.get("name", "")).strip()
        if name == player_name:
            return row
    return None


def _tier_rank_for_player(snapshot: TopNStructureSnapshot | None, player_name: str) -> int:
    if snapshot is None:
        return _TIER_OUT
    exposure_row = _exposure_row_by_name(snapshot, player_name)
    if exposure_row is None:
        return _TIER_OUT

    appearances = _as_int(exposure_row.get("appearances", 0))
    requested_count = _as_int(snapshot.get("requested_count", 0))
    must_have_min_appearances = _as_int(snapshot.get("must_have_min_appearances", 0))
    return _tier_for_appearances(
        appearances=appearances,
        requested_count=requested_count,
        must_have_min_appearances=must_have_min_appearances,
    )


def _movement_marker(previous_tier_rank: int, current_tier_rank: int) -> str:
    if previous_tier_rank == _TIER_OUT:
        return ""
    if current_tier_rank < previous_tier_rank:
        return " ▲"
    if current_tier_rank > previous_tier_rank:
        return " ▼"
    return ""


_TIER_NAMES = {_TIER_CORE: "CORE", _TIER_MUST: "MUST", _TIER_POOL: "POOL"}
_TIER_INDENT = " " * 5
_TIER_SEPARATOR = "·"


def _wrap_tier_line(label: str, items: list[str]) -> list[str]:
    """Join items with the tier separator, wrapping at the line-width budget between items."""
    lines: list[str] = []
    current = label
    first_on_line = True
    for item in items:
        candidate = f"{current}{'' if first_on_line else _TIER_SEPARATOR}{item}"
        if not first_on_line and display_width(candidate) > MOBILE_LINE_WIDTH:
            lines.append(current)
            current = f"{_TIER_INDENT}{item}"
        else:
            current = candidate if not first_on_line else f"{current} {item}"
        first_on_line = False
    lines.append(current)
    return lines


def _tier_players(snapshot: TopNStructureSnapshot, tier_rank: int) -> list[str]:
    """Names in tier ``tier_rank``: most appearances first, then highest average points, then last name."""
    requested_count = _as_int(snapshot.get("requested_count", 0))
    must_have_min_appearances = _as_int(snapshot.get("must_have_min_appearances", 0))
    members: list[tuple[int, float, str]] = []
    for row in snapshot.get("exposures", []):
        name = str(row.get("name", "")).strip()
        appearances = _as_int(row.get("appearances", 0))
        if name and tier_rank == _tier_for_appearances(
            appearances=appearances,
            requested_count=requested_count,
            must_have_min_appearances=must_have_min_appearances,
        ):
            members.append((appearances, _as_float(row.get("avg_points", 0.0)), name))
    members.sort(key=lambda member: (-member[0], -member[1], last_name(member[2]), member[2]))
    return [name for _, _, name in members]


def _tier_piece(
    *,
    shown: list[str],
    omitted: int,
    previous_snapshot: TopNStructureSnapshot | None,
    tier_rank: int,
    names: dict[str, str],
) -> TierPiece | None:
    """The tier's shown players, each with the tier it moved from; ``None`` for an empty tier."""
    if not shown:
        return None
    entries = []
    for name in shown:
        previous_rank = _tier_rank_for_player(previous_snapshot, name)
        arrow = _movement_marker(previous_rank, tier_rank).strip()
        entries.append(TierEntry(names[name], arrow, _TIER_NAMES[previous_rank].title() if arrow else ""))
    return TierPiece(_TIER_NAMES[tier_rank].title(), entries, omitted)


def _tier_text_lines(tier: TierPiece) -> list[str]:
    """The stage 1 text lines for a tier: a movement marker after each moved player."""
    labels = [f"{entry.name} {entry.arrow}" if entry.arrow else entry.name for entry in tier.entries]
    if tier.omitted:
        labels.append(f"+{tier.omitted} more")
    return _wrap_tier_line(tier.label.upper(), labels)


def _mover_context(
    player_name: str,
    snapshot: TopNStructureSnapshot,
    previous_snapshot: TopNStructureSnapshot | None,
) -> tuple[str, str]:
    row = _exposure_row_by_name(snapshot, player_name)
    if row is None and previous_snapshot is not None:
        row = _exposure_row_by_name(previous_snapshot, player_name)

    if row is None:
        return ("---", "?")

    team_raw = str(row.get("team", "")).strip()
    team = team_initials(team_raw) if team_raw else ""
    if not team:
        team = "---"

    position_raw = str(row.get("position", "")).strip()
    position = short_position(position_raw) if position_raw else ""
    if not position:
        position = "?"
    return (team, position)


def _select_movers_with_tie_expansion(
    movers: list[TopNExposureMove],
    *,
    base_count: int,
    hard_cap: int,
) -> tuple[list[TopNExposureMove], int]:
    if not movers:
        return ([], 0)

    base = max(1, base_count)
    cap = max(base, hard_cap)

    if len(movers) <= base:
        return (movers[:cap], 0)

    cutoff_abs_delta = abs(movers[base - 1]["delta_pp"])
    selected = [move for move in movers if abs(move["delta_pp"]) >= cutoff_abs_delta]
    if len(selected) <= cap:
        return (selected, 0)
    omitted = len(selected) - cap
    return (selected[:cap], omitted)


_MOVER_SQUARES = 5
_FILLED_SQUARE = "■"
_EMPTY_SQUARE = "□"


def _count_squares(count: int, requested: int) -> str:
    """``count`` of ``requested`` lineups as up to five squares, rounded half up."""
    width = min(requested, _MOVER_SQUARES)
    filled = min(width, (2 * count * width + requested) // (2 * requested))
    return _FILLED_SQUARE * filled + _EMPTY_SQUARE * (width - filled)


def _appearances(snapshot: TopNStructureSnapshot | None, player_name: str) -> int:
    """The lineups ``player_name`` is in for ``snapshot``; 0 when absent."""
    row = _exposure_row_by_name(snapshot, player_name) if snapshot is not None else None
    return _as_int(row.get("appearances", 0)) if row is not None else 0


def _mover_cells(
    move: TopNExposureMove,
    snapshot: TopNStructureSnapshot,
    previous_snapshot: TopNStructureSnapshot | None,
    requested: int,
    names: dict[str, str],
) -> tuple[str, str, str, str, str]:
    """Sign, display name, team, position and `■□ before→after` tail for one mover.

    Counts are lineups out of the ``requested`` count, which is shown as ``/N`` when it is above five.
    """
    before = _appearances(previous_snapshot, move["name"])
    after = _appearances(snapshot, move["name"])
    suffix = f"/{requested}" if requested > _MOVER_SQUARES else ""
    team, position = _mover_context(move["name"], snapshot, previous_snapshot)
    sign = "+" if move["delta_pp"] > 0 else "-"
    return (sign, names[move["name"]], team, position, f"{_count_squares(after, requested)} {before}→{after}{suffix}")


def _render_mover_rows(
    movers: list[TopNExposureMove],
    snapshot: TopNStructureSnapshot,
    previous_snapshot: TopNStructureSnapshot | None,
    names: dict[str, str],
) -> list[str]:
    """Risers (`+`) then fallers (`-`), as diff rows: name, team, position, squares, before→after lineup counts."""
    requested = max(1, _as_int(snapshot.get("requested_count", 0)))
    cells = [
        _mover_cells(move, snapshot, previous_snapshot, requested, names)
        for move in sorted(movers, key=lambda move: move["delta_pp"] < 0)
    ]
    team_width = max(len(team) for _, _, team, _, _ in cells)
    position_width = max(len(position) for _, _, _, position, _ in cells)
    return fit_name_column(
        [
            (f"{sign} ", name, f" {team.ljust(team_width)} {position.ljust(position_width)} {tail}")
            for sign, name, team, position, tail in cells
        ]
    )


def _message_names(shown_by_tier: dict[int, list[str]], movers: list[TopNExposureMove]) -> dict[str, str]:
    """The message's one display-name mapping: the players shown in tiers plus the movers."""
    shown = [name for players in shown_by_tier.values() for name in players]
    return display_names([*shown, *(move["name"] for move in movers)])


def _tier_pieces(
    tiers: dict[int, list[str]],
    shown_by_tier: dict[int, list[str]],
    previous_snapshot: TopNStructureSnapshot | None,
    names: dict[str, str],
) -> list[TierPiece]:
    pieces = (
        _tier_piece(
            shown=shown,
            omitted=len(tiers[tier_rank]) - len(shown),
            previous_snapshot=previous_snapshot,
            tier_rank=tier_rank,
            names=names,
        )
        for tier_rank, shown in shown_by_tier.items()
    )
    return [piece for piece in pieces if piece is not None]


def _build_pieces(
    snapshot: TopNStructureSnapshot,
    diff: TopNStructureDiff,
    previous_snapshot: TopNStructureSnapshot | None,
    topn_structure_movers_count: int,
    topn_structure_movers_hard_cap: int,
    topn_structure_tier_max_names: int,
) -> TopNPieces:
    tier_max_names = max(1, int(topn_structure_tier_max_names))
    movers_count = max(1, int(topn_structure_movers_count))
    movers_hard_cap = max(movers_count, int(topn_structure_movers_hard_cap))

    found = _as_int(snapshot.get("found_count", 0))
    requested = _as_int(snapshot.get("requested_count", 0))
    min_diff = _as_int(snapshot.get("min_lineup_diff", 0))
    selected_movers, omitted_tied = _select_movers_with_tie_expansion(
        diff["exposure_movers"],
        base_count=movers_count,
        hard_cap=movers_hard_cap,
    )
    tiers = {rank: _tier_players(snapshot, rank) for rank in (_TIER_CORE, _TIER_MUST, _TIER_POOL)}
    shown_by_tier = {rank: players[:tier_max_names] for rank, players in tiers.items()}
    names = _message_names(shown_by_tier, selected_movers)
    mover_rows: list[str] = []
    if selected_movers:
        mover_rows.extend(_render_mover_rows(selected_movers, snapshot, previous_snapshot, names))
    if omitted_tied > 0:
        mover_rows.append(f"(+{omitted_tied} tied)")
    return TopNPieces(
        header=f"Top-{requested} · {found}/{requested} · min diff {min_diff}",
        tiers=_tier_pieces(tiers, shown_by_tier, previous_snapshot, names),
        mover_rows=mover_rows,
    )


def render_topn_structure_notification(
    snapshot: TopNStructureSnapshot,
    diff: TopNStructureDiff,
    *,
    previous_snapshot: TopNStructureSnapshot | None = None,
    topn_structure_movers_count: int = 5,
    topn_structure_movers_hard_cap: int = 7,
    topn_structure_tier_max_names: int = 8,
) -> TopNNotification:
    """The Top-N notification as its stage 1 text and as a Components V2 container, from the same pieces."""
    pieces = _build_pieces(
        snapshot,
        diff,
        previous_snapshot,
        topn_structure_movers_count,
        topn_structure_movers_hard_cap,
        topn_structure_tier_max_names,
    )
    lines = [pieces.header]
    for tier in pieces.tiers:
        lines.extend(_tier_text_lines(tier))
    lines.extend(pieces.mover_rows)
    text = render_full_block_discord_notification([NotificationSection(title=None, lines=lines, fence_language="diff")])
    return TopNNotification(text=text, container=build_topn_card(pieces))


def render_topn_structure_message(
    snapshot: TopNStructureSnapshot,
    diff: TopNStructureDiff,
    *,
    previous_snapshot: TopNStructureSnapshot | None = None,
    topn_structure_movers_count: int = 5,
    topn_structure_movers_hard_cap: int = 7,
    topn_structure_tier_max_names: int = 8,
) -> str:
    return render_topn_structure_notification(
        snapshot,
        diff,
        previous_snapshot=previous_snapshot,
        topn_structure_movers_count=topn_structure_movers_count,
        topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
        topn_structure_tier_max_names=topn_structure_tier_max_names,
    ).text
