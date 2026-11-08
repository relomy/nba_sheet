from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from nba_sheet.services.topn_structure_diff import (
    build_topn_structure_snapshot,
    build_topn_structure_stabilization_fingerprint,
    diff_topn_structure_snapshots,
)
from nba_sheet.services.topn_structure_notification_state import (
    default_cooldown_state,
    default_notification_state,
    default_stabilization_state,
    default_topn_snapshot,
    normalize_notification_state,
)
from nba_sheet.services.topn_structure_rendering import (
    TopNNotification as TopNNotification,
)
from nba_sheet.services.topn_structure_rendering import (
    render_topn_structure_message,
    render_topn_structure_notification,
)
from nba_sheet.services.types import (
    EtrTopNAnalysis,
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
        return _cleared_suppress(
            current_state,
            current_snapshot,
            diff,
            _empty_diff_reasons(current_state, current_snapshot),
        )

    send_kwargs = {
        "cooldown_minutes": topn_structure_notification_cooldown_minutes,
        "movers_count": topn_structure_movers_count,
        "movers_hard_cap": topn_structure_movers_hard_cap,
        "tier_max_names": topn_structure_tier_max_names,
    }
    if _is_immediate_change(reasons):
        return _send_decision(current_state, current_snapshot, baseline_snapshot, diff, reasons, now, **send_kwargs)

    if not _has_stabilized_change(reasons):
        return _cleared_suppress(current_state, current_snapshot, diff, ["no_significant_change"])

    return _stabilized_decision(
        current_state,
        current_snapshot,
        baseline_snapshot,
        diff,
        reasons,
        now,
        next_stabilization_state,
        next_run_count,
        runs=topn_structure_stabilization_runs,
        **send_kwargs,
    )


def _cleared_suppress(
    current_state: TopNStructureNotificationState,
    current_snapshot,
    diff,
    reasons: list[str],
) -> TopNStructureNotificationDecision:
    next_state = _clone_state(current_state)
    _clear_ephemeral_state(next_state)
    return {
        "action": "suppress",
        "reasons": reasons,
        "message": None,
        "container": None,
        "next_state": next_state,
        "snapshot": current_snapshot,
        "diff": diff,
    }


def _empty_diff_reasons(current_state: TopNStructureNotificationState, current_snapshot) -> list[str]:
    candidate_snapshot = _candidate_snapshot_from_state(current_state)
    if candidate_snapshot is not None and candidate_snapshot != current_snapshot:
        return ["reverted_to_baseline"]
    return ["no_change"]


def _send_decision(
    current_state,
    current_snapshot,
    baseline_snapshot,
    diff,
    reasons,
    now: datetime,
    *,
    cooldown_minutes: int,
    movers_count: int,
    movers_hard_cap: int,
    tier_max_names: int,
) -> TopNStructureNotificationDecision:
    next_state = _clone_state(current_state)
    next_state["last_sent_topn_snapshot"] = current_snapshot
    next_state["last_topn_alert_sent_at"] = now
    next_state["pending_stabilization"] = default_stabilization_state()
    next_state["deferred_cooldown"] = {
        "snapshot": current_snapshot,
        "until": now + timedelta(minutes=cooldown_minutes),
    }
    notification = render_topn_structure_notification(
        current_snapshot,
        diff,
        previous_snapshot=baseline_snapshot,
        topn_structure_movers_count=movers_count,
        topn_structure_movers_hard_cap=movers_hard_cap,
        topn_structure_tier_max_names=tier_max_names,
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


def _stabilized_decision(
    current_state,
    current_snapshot,
    baseline_snapshot,
    diff,
    reasons,
    now: datetime,
    next_stabilization_state,
    next_run_count: int,
    *,
    runs: int,
    cooldown_minutes: int,
    movers_count: int,
    movers_hard_cap: int,
    tier_max_names: int,
) -> TopNStructureNotificationDecision:
    cooldown_until = current_state.get("deferred_cooldown", {}).get("until")
    cooldown_active = isinstance(cooldown_until, datetime) and now < cooldown_until

    if cooldown_active:
        next_state = _clone_state(current_state)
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

    if runs <= 1 or next_run_count >= runs:
        return _send_decision(
            current_state,
            current_snapshot,
            baseline_snapshot,
            diff,
            reasons,
            now,
            cooldown_minutes=cooldown_minutes,
            movers_count=movers_count,
            movers_hard_cap=movers_hard_cap,
            tier_max_names=tier_max_names,
        )

    next_state = _clone_state(current_state)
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
