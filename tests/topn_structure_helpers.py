from __future__ import annotations

from datetime import datetime, timezone
from typing import cast

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import EtrTopNAnalysis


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
