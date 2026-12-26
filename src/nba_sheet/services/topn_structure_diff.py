"""Top-N structure snapshots, the diff between two of them, and the stabilization fingerprint."""

from __future__ import annotations

import json

from nba_sheet.services.topn_structure_notification_state import default_topn_snapshot, normalize_topn_snapshot
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    TopNExposureMove,
    TopNStructureDiff,
    TopNStructureReason,
    TopNStructureSnapshot,
)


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


def _fingerprint_payload_for_reason(reason: TopNStructureReason, diff: TopNStructureDiff) -> dict[str, object]:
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
    reasons: list[TopNStructureReason],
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
