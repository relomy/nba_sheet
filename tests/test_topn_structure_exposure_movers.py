from __future__ import annotations

from datetime import datetime, timezone
from typing import cast

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    decide_topn_structure_notification,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
)
from nba_sheet.services.types import EtrTopNAnalysis
from tests.topn_structure_helpers import _analysis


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
                    "appearances": 3,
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
    message = render_topn_structure_message(current, diff, previous_snapshot=baseline)
    assert message.splitlines()[-2] == "+ Bravo B SG ■■■□□ 2→3"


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
        cast(EtrTopNAnalysis, current),
        state,
        now=datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc),
        topn_structure_exposure_move_threshold=5.0,
    )

    assert diff["exposure_movers"] == []
    assert "exposure_threshold" not in decision["reasons"]
    assert decision["action"] == "suppress"
