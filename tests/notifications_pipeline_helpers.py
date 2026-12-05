"""Shared builders for the notifications pipeline tests (ticket #85)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import EtrTopNAnalysis, LineupEntry, NotifyLineups, OptimalLineups
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryTopNNotificationStateStore,
    lineup_entry,
    opto,
    quiet_notification_settings,
)


def _player(name: str, position: str, points: float, salary: int = 5000) -> LineupEntry:
    entry = lineup_entry("ETR DK Points", name, position, points, salary=salary)
    entry["Tipoff (ET)"] = "2026-03-22 19:30"
    return entry


def _etr_optimal(lineup: list[LineupEntry]) -> OptimalLineups:
    return {"ETR DK Points": opto("ETR DK Points", lineup, total_salary=49800, total_points=266.9)}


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
) -> InMemoryTopNNotificationStateStore:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = snapshot
    state["last_topn_alert_sent_at"] = alert_sent_at
    if cooldown_until is not None:
        state["deferred_cooldown"] = {
            "snapshot": snapshot,
            "until": cooldown_until,
        }
    return InMemoryTopNNotificationStateStore(state)


def run_pipeline(
    optimal: OptimalLineups,
    bot: object,
    *,
    notify_lineups: NotifyLineups,
    send_notifications: bool = True,
    discord_components_v2: bool = False,
    topn: TopNNotificationSettings | None = None,
    **overrides: Any,
) -> None:
    """Run the pipeline with empty projections, empty Top-N state and sends enabled; keyword arguments override."""
    kwargs: dict[str, Any] = {
        "required_players": [],
        "ignored_players": [],
        "constraint_conflicts": [],
        "etr_data_available": True,
        "combined_dict": {},
        "etr_dict": {},
        "flabs_dict": {},
        "combined_all_dict": {},
        "topn_state_store": InMemoryTopNNotificationStateStore(),
        "clock": FixedClock(),
    }
    kwargs.update(overrides)
    settings = quiet_notification_settings(
        notify_lineups=notify_lineups,
        send_notifications=send_notifications,
        discord_components_v2=discord_components_v2,
        topn=topn,
    )
    handle_notifications_and_changes(optimal, cast(WebhookSender, bot), settings=settings, **kwargs)
