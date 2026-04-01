from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from nba_sheet.services.topn_structure_notification_state import (
    default_cooldown_state,
    default_notification_state,
    default_stabilization_state,
    default_topn_snapshot,
    normalize_notification_state,
    normalize_topn_snapshot,
)
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    TopNExposureMove,
    TopNStabilizationState,
    TopNStructureDiff,
    TopNStructureNotificationDecision,
    TopNStructureNotificationState,
    TopNStructureSnapshot,
)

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


extract_topn_structure_snapshot = build_topn_structure_snapshot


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
    exposure_movers.sort(key=lambda row: (-abs(row["delta_pp"]), row["name"]))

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


derive_topn_structure_diff = diff_topn_structure_snapshots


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


def _format_delta_section(label: str, added: list[str], removed: list[str]) -> str | None:
    if not added and not removed:
        return None
    parts: list[str] = []
    parts.extend(f"+{name}" for name in added)
    parts.extend(f"-{name}" for name in removed)
    return f"{label}: {' '.join(parts)}"


def render_topn_structure_message(
    snapshot: TopNStructureSnapshot,
    diff: TopNStructureDiff,
    reasons: list[str],
) -> str:
    lines = [
        f"[Top-N Structure] {int(snapshot.get('found_count', 0))}/{int(snapshot.get('requested_count', 0))} found | "
        f"min diff {int(snapshot.get('min_lineup_diff', 0))}"
    ]

    for label, added, removed in (
        ("Core Locks", diff["core_added"], diff["core_removed"]),
        ("Must-Haves", diff["must_have_added"], diff["must_have_removed"]),
        ("Strong Pool", diff["strong_pool_added"], diff["strong_pool_removed"]),
    ):
        rendered = _format_delta_section(label, added, removed)
        if rendered:
            lines.append(rendered)

    if diff["feasibility_toggled"]:
        from_text = "yes" if diff["feasibility_from"] else "no"
        to_text = "yes" if diff["feasibility_to"] else "no"
        lines.append(f"Feasibility: {from_text} -> {to_text}")

    if diff["exposure_movers"]:
        lines.append("Exposure Movers:")
        for mover in diff["exposure_movers"]:
            sign = "+" if mover["delta_pp"] > 0 else ""
            lines.append(
                f"- {mover['name']} {sign}{mover['delta_pp']:.1f} pp "
                f"({mover['baseline_exposure_pct']:.1f} -> {mover['current_exposure_pct']:.1f})"
            )

    if reasons:
        lines.append(f"Reasons: {', '.join(reasons)}")

    return "\n".join(lines)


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
        message = render_topn_structure_message(current_snapshot, diff, reasons)
        return {
            "action": "send",
            "reasons": reasons,
            "message": message,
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
        message = render_topn_structure_message(current_snapshot, diff, reasons)
        return {
            "action": "send",
            "reasons": reasons,
            "message": message,
            "next_state": next_state,
            "snapshot": current_snapshot,
            "diff": diff,
        }

    next_state["pending_stabilization"] = next_stabilization_state
    return {
        "action": "defer",
        "reasons": reasons,
        "message": None,
        "next_state": next_state,
        "snapshot": current_snapshot,
        "diff": diff,
    }


evaluate_topn_structure_notification = decide_topn_structure_notification


__all__ = [
    "build_topn_structure_snapshot",
    "build_topn_structure_stabilization_fingerprint",
    "decide_topn_structure_notification",
    "derive_topn_structure_diff",
    "diff_topn_structure_snapshots",
    "evaluate_topn_structure_notification",
    "extract_topn_structure_snapshot",
    "render_topn_structure_message",
]
