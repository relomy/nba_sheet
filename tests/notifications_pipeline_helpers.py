"""Shared builders for the notifications pipeline tests (ticket #85)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import EtrTopNAnalysis, LineupEntry, OptimalLineups
from tests.lineup_notification_helpers import FixedClock, lineup_entry, opto


def _player(name: str, position: str, points: float, salary: int = 5000) -> LineupEntry:
    entry = lineup_entry("ETR DK Points", name, position, points, salary=salary)
    entry["Tipoff (ET)"] = "2026-03-22 19:30"
    return entry


def _etr_optimal(lineup: list[LineupEntry]) -> OptimalLineups:
    return {"ETR DK Points": opto("ETR DK Points", lineup, total_salary=49800, total_points=266.9)}


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def _topn_analysis(
    *,
    core_locks: list[str] | None = None,
    must_haves: list[str] | None = None,
    strong_pool: list[str] | None = None,
    exposures: list[dict[str, object]] | None = None,
    requested_count: int = 5,
    found_count: int = 5,
) -> EtrTopNAnalysis:
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": requested_count,
            "found_count": found_count,
            "min_lineup_diff": 2,
            "must_have_min_appearances": 3,
            "core_locks": core_locks or [],
            "must_haves": must_haves or [],
            "strong_pool": strong_pool or [],
            "exposures": exposures
            or [
                {
                    "name": "Alpha",
                    "team": "MIN",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 75.0,
                    "avg_points": 35.0,
                }
            ],
            "ranked_lineups": [],
            "warning": None,
        },
    )


def _seed_topn_state(
    snapshot: EtrTopNAnalysis, *, alert_sent_at: datetime, cooldown_until: datetime | None = None
) -> None:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = snapshot
    state["last_topn_alert_sent_at"] = alert_sent_at
    if cooldown_until is not None:
        state["deferred_cooldown"] = {
            "snapshot": snapshot,
            "until": cooldown_until,
        }
    topn_state.save_notification_state(state)


def run_pipeline(optimal: OptimalLineups, bot: object, **overrides: Any) -> None:
    """Run the pipeline with empty projections and sends enabled; keyword arguments override."""
    kwargs: dict[str, Any] = {
        "required_players": [],
        "ignored_players": [],
        "constraint_conflicts": [],
        "etr_data_available": True,
        "combined_dict": {},
        "etr_dict": {},
        "flabs_dict": {},
        "combined_all_dict": {},
        "send_notifications": True,
        "clock": FixedClock(),
    }
    kwargs.update(overrides)
    handle_notifications_and_changes(optimal, cast(WebhookSender, bot), **kwargs)
