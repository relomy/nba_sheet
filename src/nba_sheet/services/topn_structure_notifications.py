from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Literal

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
from nba_sheet.services.topn_structure_notification_state import (
    default_cooldown_state,
    default_notification_state,
    default_stabilization_state,
    default_topn_snapshot,
    normalize_notification_state,
    normalize_topn_snapshot,
)
from nba_sheet.services.types import (
    EtrExposureRow,
    EtrTopNAnalysis,
    TopNExposureMove,
    TopNStabilizationState,
    TopNStructureDiff,
    TopNStructureNotificationDecision,
    TopNStructureNotificationState,
    TopNStructureSnapshot,
)


@dataclass(frozen=True)
class TopNNotification:
    """A Top-N notification rendered both ways: the stage 1 ``text`` and the Components V2 ``container``."""

    text: str
    container: dict


TopNStructureReason = Literal[
    "baseline_seeded",
    "core_changed",
    "feasibility_toggled",
    "notifications_disabled",
    "no_change",
    "no_significant_change",
    "must_have_changed",
    "strong_pool_changed",
    "exposure_threshold",
    "reverted_to_baseline",
]


def build_topn_structure_snapshot(etr_topn_analysis: EtrTopNAnalysis) -> TopNStructureSnapshot:
    return normalize_topn_snapshot(etr_topn_analysis)


def _sorted_unique(values: list[str]) -> list[str]:
    return sorted({value for value in values if value})


def _feasible(snapshot: TopNStructureSnapshot) -> bool:
    return int(snapshot.get("found_count", 0)) >= int(snapshot.get("requested_count", 0))


def _set_delta(baseline: list[str], current: list[str]) -> tuple[list[str], list[str]]:
    baseline_set = set(_sorted_unique(baseline))
    current_set = set(_sorted_unique(current))
    added = sorted(current_set - baseline_set)
    removed = sorted(baseline_set - current_set)
    return added, removed


def _exposure_map(snapshot: TopNStructureSnapshot) -> dict[str, float]:
    exposure_map: dict[str, float] = {}
    for row in snapshot.get("exposures", []):
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        exposure_map[name] = float(row.get("exposure_pct", 0.0) or 0.0)
    return exposure_map


def _normalize_exposure_mover(move: TopNExposureMove) -> dict[str, object]:
    return {
        "name": move["name"],
        "baseline_exposure_pct": round(float(move["baseline_exposure_pct"]), 1),
        "current_exposure_pct": round(float(move["current_exposure_pct"]), 1),
        "delta_pp": round(float(move["delta_pp"]), 1),
    }


def diff_topn_structure_snapshots(
    baseline_snapshot: TopNStructureSnapshot | None,
    current_snapshot: TopNStructureSnapshot,
    *,
    exposure_move_threshold: float,
) -> TopNStructureDiff:
    baseline = baseline_snapshot or default_topn_snapshot()
    current = current_snapshot

    core_added, core_removed = _set_delta(baseline.get("core_locks", []), current.get("core_locks", []))
    must_have_added, must_have_removed = _set_delta(baseline.get("must_haves", []), current.get("must_haves", []))
    strong_pool_added, strong_pool_removed = _set_delta(baseline.get("strong_pool", []), current.get("strong_pool", []))

    baseline_feasible = _feasible(baseline)
    current_feasible = _feasible(current)

    baseline_exposures = _exposure_map(baseline)
    current_exposures = _exposure_map(current)
    exposure_names = sorted(set(baseline_exposures) | set(current_exposures))
    exposure_movers: list[TopNExposureMove] = []
    for name in exposure_names:
        baseline_pct = float(baseline_exposures.get(name, 0.0))
        current_pct = float(current_exposures.get(name, 0.0))
        raw_delta_pp = current_pct - baseline_pct
        if abs(raw_delta_pp) < exposure_move_threshold or raw_delta_pp == 0.0:
            continue
        delta_pp = round(raw_delta_pp, 1)
        exposure_movers.append(
            {
                "name": name,
                "baseline_exposure_pct": baseline_pct,
                "current_exposure_pct": current_pct,
                "delta_pp": delta_pp,
            }
        )
    # Biggest move first; among equal moves the one with the larger current exposure, then by name.
    exposure_movers.sort(key=lambda row: (-abs(row["delta_pp"]), -row["current_exposure_pct"], row["name"]))

    return {
        "core_added": core_added,
        "core_removed": core_removed,
        "must_have_added": must_have_added,
        "must_have_removed": must_have_removed,
        "strong_pool_added": strong_pool_added,
        "strong_pool_removed": strong_pool_removed,
        "feasibility_toggled": baseline_feasible != current_feasible,
        "feasibility_from": baseline_feasible,
        "feasibility_to": current_feasible,
        "exposure_movers": exposure_movers,
    }


_TIER_CORE = 0
_TIER_MUST = 1
_TIER_POOL = 2
_TIER_OUT = 3


def _fingerprint_payload_for_reason(reason: str, diff: TopNStructureDiff) -> dict[str, object]:
    if reason == "core_changed":
        return {
            "added": diff["core_added"],
            "removed": diff["core_removed"],
        }
    if reason == "feasibility_toggled":
        return {
            "from": diff["feasibility_from"],
            "to": diff["feasibility_to"],
        }
    if reason == "must_have_changed":
        return {
            "added": diff["must_have_added"],
            "removed": diff["must_have_removed"],
        }
    if reason == "strong_pool_changed":
        return {
            "added": diff["strong_pool_added"],
            "removed": diff["strong_pool_removed"],
        }
    if reason == "exposure_threshold":
        return {
            "movers": [_normalize_exposure_mover(move) for move in diff["exposure_movers"]],
        }
    return {}


def build_topn_structure_stabilization_fingerprint(
    reasons: list[str],
    diff: TopNStructureDiff,
) -> str:
    normalized_reasons = []
    for reason in sorted(dict.fromkeys(reasons)):
        normalized_reasons.append(
            {
                "reason": reason,
                "payload": _fingerprint_payload_for_reason(reason, diff),
            }
        )
    return json.dumps({"reasons": normalized_reasons}, sort_keys=True, separators=(",", ":"))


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


def _is_unseeded_state(state: TopNStructureNotificationState | None) -> bool:
    if state is None:
        return True
    return (
        state.get("last_sent_topn_snapshot") == default_topn_snapshot()
        and state.get("last_topn_alert_sent_at") is None
        and state.get("pending_stabilization") == default_stabilization_state()
        and state.get("deferred_cooldown") == default_cooldown_state()
    )


def _clone_state(state: TopNStructureNotificationState | None) -> TopNStructureNotificationState:
    if state is None:
        return default_notification_state()
    return normalize_notification_state(state)


def _clear_ephemeral_state(state: TopNStructureNotificationState) -> TopNStructureNotificationState:
    state["pending_stabilization"] = default_stabilization_state()
    state["deferred_cooldown"] = default_cooldown_state()
    return state


def _pending_stabilization_run_count(pending_stabilization: TopNStabilizationState) -> int:
    return max(0, int(pending_stabilization.get("run_count", 0)))


def _next_stabilization_state(
    *,
    current_snapshot: TopNStructureSnapshot,
    current_fingerprint: str,
    current_state: TopNStructureNotificationState,
    now: datetime,
) -> tuple[TopNStabilizationState, int]:
    pending_stabilization = current_state.get("pending_stabilization", default_stabilization_state())
    previous_fingerprint = pending_stabilization.get("fingerprint")
    previous_run_count = _pending_stabilization_run_count(pending_stabilization)
    same_fingerprint = previous_fingerprint == current_fingerprint
    next_run_count = previous_run_count + 1 if same_fingerprint and previous_run_count else 1
    next_started_at = pending_stabilization.get("started_at") if same_fingerprint else now
    return (
        {
            "snapshot": current_snapshot,
            "started_at": next_started_at,
            "fingerprint": current_fingerprint,
            "run_count": next_run_count,
        },
        next_run_count,
    )


def _seed_state(current_snapshot: TopNStructureSnapshot) -> TopNStructureNotificationState:
    seeded = default_notification_state()
    seeded["last_sent_topn_snapshot"] = current_snapshot
    return seeded


def _derive_reasons(diff: TopNStructureDiff) -> list[str]:
    reasons: list[str] = []
    if diff["core_added"] or diff["core_removed"]:
        reasons.append("core_changed")
    if diff["feasibility_toggled"]:
        reasons.append("feasibility_toggled")
    if diff["must_have_added"] or diff["must_have_removed"]:
        reasons.append("must_have_changed")
    if diff["strong_pool_added"] or diff["strong_pool_removed"]:
        reasons.append("strong_pool_changed")
    if diff["exposure_movers"]:
        reasons.append("exposure_threshold")
    return reasons


def _has_stabilized_change(reasons: list[str]) -> bool:
    return any(reason in {"must_have_changed", "strong_pool_changed", "exposure_threshold"} for reason in reasons)


def _is_immediate_change(reasons: list[str]) -> bool:
    return any(reason in {"core_changed", "feasibility_toggled"} for reason in reasons)


def _diff_is_empty(diff: TopNStructureDiff) -> bool:
    return not (
        diff["core_added"]
        or diff["core_removed"]
        or diff["must_have_added"]
        or diff["must_have_removed"]
        or diff["strong_pool_added"]
        or diff["strong_pool_removed"]
        or diff["feasibility_toggled"]
        or diff["exposure_movers"]
    )


def _candidate_snapshot_from_state(
    state: TopNStructureNotificationState,
) -> TopNStructureSnapshot | None:
    pending_snapshot = state.get("pending_stabilization", default_stabilization_state()).get("snapshot")
    if isinstance(pending_snapshot, dict):
        return pending_snapshot

    cooldown_snapshot = state.get("deferred_cooldown", default_cooldown_state()).get("snapshot")
    if isinstance(cooldown_snapshot, dict):
        return cooldown_snapshot

    return None


def decide_topn_structure_notification(
    etr_topn_analysis: EtrTopNAnalysis,
    state: TopNStructureNotificationState | None,
    *,
    now: datetime | None = None,
    topn_structure_notification_enabled: bool = True,
    topn_structure_notification_cooldown_minutes: int = 15,
    topn_structure_exposure_move_threshold: float = 20.0,
    topn_structure_stabilization_runs: int = 2,
    topn_structure_movers_count: int = 5,
    topn_structure_movers_hard_cap: int = 7,
    topn_structure_tier_max_names: int = 8,
) -> TopNStructureNotificationDecision:
    current_snapshot = build_topn_structure_snapshot(etr_topn_analysis)
    current_state = _clone_state(state)
    now = now or datetime.now(timezone.utc)

    if _is_unseeded_state(state):
        next_state = _seed_state(current_snapshot)
        return {
            "action": "suppress",
            "reasons": ["baseline_seeded"],
            "message": None,
            "container": None,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff_topn_structure_snapshots(
                None, current_snapshot, exposure_move_threshold=topn_structure_exposure_move_threshold
            ),
        }

    if not topn_structure_notification_enabled:
        baseline_snapshot = current_state.get("last_sent_topn_snapshot")
        diff = diff_topn_structure_snapshots(
            baseline_snapshot,
            current_snapshot,
            exposure_move_threshold=topn_structure_exposure_move_threshold,
        )
        current_state["last_sent_topn_snapshot"] = current_snapshot
        _clear_ephemeral_state(current_state)
        return {
            "action": "suppress",
            "reasons": ["notifications_disabled"],
            "message": None,
            "container": None,
            "next_state": current_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    baseline_snapshot = current_state.get("last_sent_topn_snapshot")
    diff = diff_topn_structure_snapshots(
        baseline_snapshot,
        current_snapshot,
        exposure_move_threshold=topn_structure_exposure_move_threshold,
    )
    reasons = _derive_reasons(diff)
    stabilization_fingerprint = build_topn_structure_stabilization_fingerprint(reasons, diff)
    next_stabilization_state, next_run_count = _next_stabilization_state(
        current_snapshot=current_snapshot,
        current_fingerprint=stabilization_fingerprint,
        current_state=current_state,
        now=now,
    )

    if _diff_is_empty(diff):
        candidate_snapshot = _candidate_snapshot_from_state(current_state)
        if candidate_snapshot is not None and candidate_snapshot != current_snapshot:
            reasons_for_empty_diff = ["reverted_to_baseline"]
        else:
            reasons_for_empty_diff = ["no_change"]
        next_state = _clone_state(current_state)
        _clear_ephemeral_state(next_state)
        return {
            "action": "suppress",
            "reasons": reasons_for_empty_diff,
            "message": None,
            "container": None,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    if _is_immediate_change(reasons):
        next_state = _clone_state(current_state)
        next_state["last_sent_topn_snapshot"] = current_snapshot
        next_state["last_topn_alert_sent_at"] = now
        next_state["pending_stabilization"] = default_stabilization_state()
        next_state["deferred_cooldown"] = {
            "snapshot": current_snapshot,
            "until": now + timedelta(minutes=topn_structure_notification_cooldown_minutes),
        }
        notification = render_topn_structure_notification(
            current_snapshot,
            diff,
            previous_snapshot=baseline_snapshot,
            topn_structure_movers_count=topn_structure_movers_count,
            topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
            topn_structure_tier_max_names=topn_structure_tier_max_names,
        )
        return {
            "action": "send",
            "reasons": reasons,
            "message": notification.text,
            "container": notification.container,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    if not _has_stabilized_change(reasons):
        next_state = _clone_state(current_state)
        _clear_ephemeral_state(next_state)
        return {
            "action": "suppress",
            "reasons": ["no_significant_change"],
            "message": None,
            "container": None,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    cooldown_until = current_state.get("deferred_cooldown", {}).get("until")
    cooldown_active = isinstance(cooldown_until, datetime) and now < cooldown_until

    next_state = _clone_state(current_state)

    if cooldown_active:
        next_state["pending_stabilization"] = next_stabilization_state
        return {
            "action": "defer",
            "reasons": reasons,
            "message": None,
            "container": None,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    if topn_structure_stabilization_runs <= 1 or next_run_count >= topn_structure_stabilization_runs:
        next_state["last_sent_topn_snapshot"] = current_snapshot
        next_state["last_topn_alert_sent_at"] = now
        next_state["pending_stabilization"] = default_stabilization_state()
        next_state["deferred_cooldown"] = {
            "snapshot": current_snapshot,
            "until": now + timedelta(minutes=topn_structure_notification_cooldown_minutes),
        }
        notification = render_topn_structure_notification(
            current_snapshot,
            diff,
            previous_snapshot=baseline_snapshot,
            topn_structure_movers_count=topn_structure_movers_count,
            topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
            topn_structure_tier_max_names=topn_structure_tier_max_names,
        )
        return {
            "action": "send",
            "reasons": reasons,
            "message": notification.text,
            "container": notification.container,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    next_state["pending_stabilization"] = next_stabilization_state
    return {
        "action": "defer",
        "reasons": reasons,
        "message": None,
        "container": None,
        "next_state": next_state,
        "snapshot": current_snapshot,
        "diff": diff,
    }


__all__ = [
    "build_topn_structure_snapshot",
    "build_topn_structure_stabilization_fingerprint",
    "decide_topn_structure_notification",
    "diff_topn_structure_snapshots",
    "render_topn_structure_message",
    "render_topn_structure_notification",
]
