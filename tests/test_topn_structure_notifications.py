from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import cast

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    build_topn_structure_stabilization_fingerprint,
    decide_topn_structure_notification,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
)
from nba_sheet.services.types import EtrTopNAnalysis, TopNStructureDiff


def _analysis(
    *,
    requested_count: int = 5,
    found_count: int = 5,
    min_lineup_diff: int = 2,
    must_have_min_appearances: int = 3,
    core_locks: list[str] | None = None,
    must_haves: list[str] | None = None,
    strong_pool: list[str] | None = None,
    exposures: list[dict[str, object]] | None = None,
    warning: str | None = None,
) -> EtrTopNAnalysis:
    lineup = {
        "Lineup": [
            {
                "Name": "Alpha",
                "Position": "PG",
                "Team": "A",
                "Salary": 6000,
                "Minutes": 34.0,
                "Eligible": "PG",
                "Game": "A@B",
                "Tipoff (ET)": "2026-03-30 19:30",
                "TipoffUtc": "2026-03-30T23:30:00+00:00",
                "TipoffSortKey": "1774913400",
                "DK Points": 35.5,
                "ETR DK Points": 35.5,
                "FL DK Points": 0.0,
                "Averaged DK Points": 0.0,
            }
        ],
        "Total Salary": 6000,
        "Total DK Points": 0.0,
        "Total ETR DK Points": 35.5,
        "Total FL DK Points": 0.0,
        "Total Averaged DK Points": 0.0,
    }
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": requested_count,
            "found_count": found_count,
            "min_lineup_diff": min_lineup_diff,
            "must_have_min_appearances": must_have_min_appearances,
            "core_locks": core_locks or [],
            "must_haves": must_haves or [],
            "strong_pool": strong_pool or [],
            "exposures": exposures
            or [
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 100.0,
                    "avg_points": 35.5,
                }
            ],
            "ranked_lineups": [lineup],
            "warning": warning,
        },
    )


def _baseline_state() -> topn_state.TopNStructureNotificationState:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = build_topn_structure_snapshot(
        _analysis(
            core_locks=["Alpha"],
            must_haves=["Beta"],
            strong_pool=["Gamma"],
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 100.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Bravo",
                    "team": "B",
                    "position": "SG",
                    "appearances": 2,
                    "exposure_pct": 50.0,
                    "avg_points": 20.0,
                },
            ],
        )
    )
    state["last_topn_alert_sent_at"] = datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)
    return state


def test_first_run_baseline_seeds_without_sending() -> None:
    current = _analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])

    decision = decide_topn_structure_notification(
        current,
        None,
        now=datetime(2026, 3, 30, 9, 30, tzinfo=timezone.utc),
    )

    assert decision["action"] == "suppress"
    assert decision["reasons"] == ["baseline_seeded"]
    assert decision["message"] is None
    assert decision["next_state"]["last_sent_topn_snapshot"] == build_topn_structure_snapshot(current)


def test_no_change_without_candidate_context_uses_no_change_reason() -> None:
    state = _baseline_state()
    current = state["last_sent_topn_snapshot"]

    decision = decide_topn_structure_notification(
        current,
        state,
        now=datetime(2026, 3, 30, 9, 30, tzinfo=timezone.utc),
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )

    assert decision["action"] == "suppress"
    assert decision["reasons"] == ["no_change"]


def test_stabilization_fingerprint_ignores_non_trigger_dimension_changes() -> None:
    baseline = _baseline_state()
    current = _analysis(
        core_locks=["Alpha"],
        must_haves=["Beta", "Delta"],
        strong_pool=["Gamma", "Echo"],
        exposures=[
            {
                "name": "Alpha",
                "team": "A",
                "position": "PG",
                "appearances": 4,
                "exposure_pct": 100.0,
                "avg_points": 35.5,
            },
            {
                "name": "Bravo",
                "team": "B",
                "position": "SG",
                "appearances": 2,
                "exposure_pct": 60.0,
                "avg_points": 24.0,
            },
        ],
    )
    second_current = _analysis(
        requested_count=8,
        found_count=8,
        core_locks=["Alpha"],
        must_haves=["Beta", "Delta"],
        strong_pool=["Gamma", "Echo"],
        exposures=cast(list[dict[str, object]], current["exposures"]),
    )
    now = datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc)

    first = decide_topn_structure_notification(
        current,
        baseline,
        now=now,
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )
    first_fingerprint = build_topn_structure_stabilization_fingerprint(first["reasons"], first["diff"])

    assert first["action"] == "defer"
    assert "must_have_changed" in first["reasons"]
    assert "strong_pool_changed" in first["reasons"]
    assert "exposure_threshold" in first["reasons"]
    assert first["next_state"]["pending_stabilization"]["snapshot"] == build_topn_structure_snapshot(current)
    assert first["next_state"]["pending_stabilization"]["fingerprint"] == first_fingerprint
    assert build_topn_structure_snapshot(current)["requested_count"] != build_topn_structure_snapshot(second_current)[
        "requested_count"
    ]

    second = decide_topn_structure_notification(
        second_current,
        first["next_state"],
        now=now + timedelta(minutes=5),
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )
    second_fingerprint = build_topn_structure_stabilization_fingerprint(second["reasons"], second["diff"])

    assert second["action"] == "send"
    assert second["reasons"] == ["must_have_changed", "strong_pool_changed", "exposure_threshold"]
    assert second["next_state"]["last_sent_topn_snapshot"] == build_topn_structure_snapshot(second_current)
    assert second_fingerprint == first_fingerprint


def test_stabilization_fingerprint_changes_when_trigger_payload_changes() -> None:
    baseline = _baseline_state()
    current = _analysis(
        core_locks=["Alpha"],
        must_haves=["Beta", "Delta"],
        strong_pool=["Gamma", "Echo"],
        exposures=[
            {
                "name": "Alpha",
                "team": "A",
                "position": "PG",
                "appearances": 4,
                "exposure_pct": 100.0,
                "avg_points": 35.5,
            },
            {
                "name": "Bravo",
                "team": "B",
                "position": "SG",
                "appearances": 2,
                "exposure_pct": 60.0,
                "avg_points": 24.0,
            },
        ],
    )
    changed = _analysis(
        core_locks=["Alpha"],
        must_haves=["Beta", "Delta", "Zeta"],
        strong_pool=["Gamma", "Echo"],
        exposures=cast(list[dict[str, object]], current["exposures"]),
    )
    now = datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc)

    first = decide_topn_structure_notification(
        current,
        baseline,
        now=now,
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )
    second = decide_topn_structure_notification(
        changed,
        first["next_state"],
        now=now + timedelta(minutes=5),
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )

    assert first["action"] == "defer"
    assert second["action"] == "defer"
    assert build_topn_structure_stabilization_fingerprint(first["reasons"], first["diff"]) != build_topn_structure_stabilization_fingerprint(
        second["reasons"], second["diff"]
    )
    assert second["next_state"]["pending_stabilization"]["fingerprint"] == build_topn_structure_stabilization_fingerprint(
        second["reasons"], second["diff"]
    )
    assert second["next_state"]["pending_stabilization"]["run_count"] == 1


def test_cooldown_defers_then_sends_when_still_significant_after_cooldown() -> None:
    baseline = _baseline_state()
    current = _analysis(
        core_locks=["Alpha"],
        must_haves=["Beta", "Delta"],
        strong_pool=["Gamma"],
        exposures=[
            {
                "name": "Alpha",
                "team": "A",
                "position": "PG",
                "appearances": 4,
                "exposure_pct": 100.0,
                "avg_points": 35.5,
            },
            {
                "name": "Bravo",
                "team": "B",
                "position": "SG",
                "appearances": 2,
                "exposure_pct": 66.0,
                "avg_points": 25.0,
            },
        ],
    )
    start = datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc)
    baseline["deferred_cooldown"] = {
        "snapshot": build_topn_structure_snapshot(
            _analysis(
                core_locks=["Alpha"],
                must_haves=["Beta"],
                strong_pool=["Gamma"],
                exposures=[
                    {
                        "name": "Alpha",
                        "team": "A",
                        "position": "PG",
                        "appearances": 4,
                        "exposure_pct": 100.0,
                        "avg_points": 35.5,
                    },
                    {
                        "name": "Bravo",
                        "team": "B",
                        "position": "SG",
                        "appearances": 2,
                        "exposure_pct": 50.0,
                        "avg_points": 20.0,
                    },
                ],
            )
        ),
        "until": start + timedelta(minutes=15),
    }
    assert baseline["deferred_cooldown"]["until"] > start

    deferred = decide_topn_structure_notification(
        current,
        baseline,
        now=start,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )

    assert deferred["action"] == "defer"

    later = decide_topn_structure_notification(
        current,
        deferred["next_state"],
        now=start + timedelta(minutes=16),
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )

    assert later["action"] == "send"
    assert later["message"] is not None
    assert later["message"].startswith("[Top-N Structure] 5/5 found | min diff 2")


def test_cooldown_reversion_suppresses() -> None:
    baseline = _baseline_state()
    reverted = baseline["last_sent_topn_snapshot"]
    state = baseline
    state["deferred_cooldown"] = {
        "snapshot": build_topn_structure_snapshot(
            _analysis(core_locks=["Alpha"], must_haves=["Beta", "Delta"], strong_pool=["Gamma"])
        ),
        "until": datetime(2026, 3, 30, 10, 15, tzinfo=timezone.utc),
    }

    decision = decide_topn_structure_notification(
        reverted,
        state,
        now=datetime(2026, 3, 30, 10, 16, tzinfo=timezone.utc),
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_stabilization_runs=2,
        topn_structure_exposure_move_threshold=5.0,
    )

    assert decision["action"] == "suppress"
    assert "reverted_to_baseline" in decision["reasons"]


def test_exposure_missing_player_treated_as_zero_and_sorted_by_abs_delta_desc() -> None:
    baseline = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 10.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Bravo",
                    "team": "B",
                    "position": "SG",
                    "appearances": 2,
                    "exposure_pct": 70.0,
                    "avg_points": 20.0,
                },
            ]
        )
    )
    current = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 25.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Charlie",
                    "team": "C",
                    "position": "SF",
                    "appearances": 1,
                    "exposure_pct": 5.0,
                    "avg_points": 12.0,
                },
            ]
        )
    )

    diff = diff_topn_structure_snapshots(baseline, current, exposure_move_threshold=0.0)

    assert [move["name"] for move in diff["exposure_movers"]] == ["Bravo", "Alpha", "Charlie"]
    assert diff["exposure_movers"][0]["baseline_exposure_pct"] == 70.0
    assert diff["exposure_movers"][0]["current_exposure_pct"] == 0.0
    assert diff["exposure_movers"][0]["delta_pp"] == -70.0


def test_exposure_threshold_filters_below_threshold_movers_and_reason() -> None:
    baseline = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 10.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Bravo",
                    "team": "B",
                    "position": "SG",
                    "appearances": 2,
                    "exposure_pct": 20.0,
                    "avg_points": 20.0,
                },
            ]
        )
    )
    current = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 13.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Bravo",
                    "team": "B",
                    "position": "SG",
                    "appearances": 2,
                    "exposure_pct": 27.0,
                    "avg_points": 20.0,
                },
                {
                    "name": "Charlie",
                    "team": "C",
                    "position": "SF",
                    "appearances": 1,
                    "exposure_pct": 4.0,
                    "avg_points": 12.0,
                },
            ]
        )
    )

    diff = diff_topn_structure_snapshots(baseline, current, exposure_move_threshold=5.0)

    assert [move["name"] for move in diff["exposure_movers"]] == ["Bravo"]
    assert diff["exposure_movers"][0]["delta_pp"] == 7.0
    assert "Alpha" not in render_topn_structure_message(current, diff, reasons=["exposure_threshold"])


def test_exposure_threshold_omits_below_threshold_movers_and_reason() -> None:
    baseline = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 10.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Bravo",
                    "team": "B",
                    "position": "SG",
                    "appearances": 2,
                    "exposure_pct": 20.0,
                    "avg_points": 20.0,
                },
            ]
        )
    )
    current = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 13.0,
                    "avg_points": 35.5,
                },
                {
                    "name": "Bravo",
                    "team": "B",
                    "position": "SG",
                    "appearances": 2,
                    "exposure_pct": 17.0,
                    "avg_points": 20.0,
                },
            ]
        )
    )
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = baseline
    state["last_topn_alert_sent_at"] = datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)

    diff = diff_topn_structure_snapshots(baseline, current, exposure_move_threshold=5.0)
    decision = decide_topn_structure_notification(
        current,
        state,
        now=datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc),
        topn_structure_exposure_move_threshold=5.0,
    )

    assert diff["exposure_movers"] == []
    assert "exposure_threshold" not in decision["reasons"]
    assert decision["action"] == "suppress"


def test_renderer_sections_and_notation() -> None:
    snapshot = build_topn_structure_snapshot(_analysis(found_count=4, requested_count=5, min_lineup_diff=3))
    diff = cast(
        TopNStructureDiff,
        {
            "core_added": ["Delta"],
            "core_removed": ["Alpha"],
            "must_have_added": ["Echo"],
            "must_have_removed": ["Beta"],
            "strong_pool_added": ["Foxtrot"],
            "strong_pool_removed": ["Gamma"],
            "feasibility_toggled": True,
            "feasibility_from": False,
            "feasibility_to": True,
            "exposure_movers": [
                {
                    "name": "Bravo",
                    "baseline_exposure_pct": 12.0,
                    "current_exposure_pct": 18.5,
                    "delta_pp": 6.5,
                },
                {
                    "name": "Charlie",
                    "baseline_exposure_pct": 30.0,
                    "current_exposure_pct": 15.0,
                    "delta_pp": -15.0,
                },
            ],
        },
    )

    message = render_topn_structure_message(
        snapshot,
        diff,
        reasons=[
            "core_changed",
            "must_have_changed",
            "strong_pool_changed",
            "feasibility_toggled",
            "exposure_threshold",
        ],
    )

    assert message.splitlines()[0] == "[Top-N Structure] 4/5 found | min diff 3"
    assert "Core Locks: +Delta -Alpha" in message
    assert "Must-Haves: +Echo -Beta" in message
    assert "Strong Pool: +Foxtrot -Gamma" in message
    assert "Exposure Movers:" in message
    assert "Charlie -15.0 pp" in message
    assert "Bravo +6.5 pp" in message
    assert (
        "Reasons: core_changed, must_have_changed, strong_pool_changed, feasibility_toggled, exposure_threshold"
        in message
    )
