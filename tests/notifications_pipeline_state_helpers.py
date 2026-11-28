"""Helpers for the notifications pipeline state tests: metric constants, lineup and state builders, and the pipeline runner."""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import notifications_pipeline
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.types import EtrTopNAnalysis, LineupResult, MetricNotificationState, OptimalLineups
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)

METRIC = "ETR DK Points"

AVERAGED_METRIC = "Averaged DK Points"

FL_METRIC = "FL DK Points"


def lineup(metric: str, entries: list[tuple[str, float]]) -> LineupResult:
    positions = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    return opto(
        metric,
        [
            lineup_entry(metric, name, positions[idx % len(positions)], points, team="T", salary=5000 + (100 * idx))
            for idx, (name, points) in enumerate(entries)
        ],
    )


def metric_state(
    current: LineupResult,
    last_notified: LineupResult | None,
    *,
    projections: dict | None = None,
    pending: bool = False,
    undelivered: bool = False,
) -> MetricNotificationState:
    return {
        "current_lineup": current,
        "last_notified_lineup": last_notified,
        "last_notified_projections": projections,
        "pending_bootstrap_notification": pending,
        "undelivered": undelivered,
        "undelivered_debug_note": None,
    }


def run_pipeline(
    *,
    store: InMemoryNotificationStateStore,
    optimal_lineups: OptimalLineups,
    bot: RecordingSender,
    send_notifications: bool,
    notify_lineups: dict[str, bool],
    threshold: float = 0.5,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
    etr_topn_analysis: EtrTopNAnalysis | None = None,
    topn_structure_notification_enabled: bool = True,
    topn_structure_notification_cooldown_minutes: int = 15,
    topn_structure_exposure_move_threshold: float = 20.0,
    topn_structure_stabilization_runs: int = 2,
) -> None:
    notifications_pipeline.handle_notifications_and_changes(
        optimal_lineups=optimal_lineups,
        bot=cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups=notify_lineups,
        send_notifications=send_notifications,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        flabs_status="available",
        lineup_notification_delta_threshold=threshold,
        state_store=store,
        clock=FixedClock(),
        etr_topn_analysis=cast(Any, etr_topn_analysis),
        topn_structure_notification_enabled=topn_structure_notification_enabled,
        topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
        topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
        topn_structure_stabilization_runs=topn_structure_stabilization_runs,
    )


def swap_message(new_points: float, *, data_age: str = "ETR n/a · FL n/a") -> str:
    """The ETR message for an A + B -> A + C swap, where C scores ``new_points`` (no projection tables, so no deltas)."""
    delta = new_points - 50.0
    alert = "🚨 " if abs(delta) >= 5.0 else ""
    return (
        f"{alert}**ETR Opto** · 1 swap {'↗' if delta >= 0 else '↘'} {50.0 + new_points:.1f} ({delta:+.1f})\n"
        f"-# {data_age}\n"
        "```diff\n"
        "  POS PLAYER  TM SAL  PTS\n"
        "  PG  A       T  5.0 50.0\n"
        f"+ SG  C       T  5.1 {new_points:4.1f}\n"
        "\n"
        "- SG  B       T  5.1 50.0\n"
        "```\n───\n```diff\n+ IN  C\n- OUT B\n```"
    )


OLD = lineup(METRIC, [("A", 50.0), ("B", 50.0)])

AVERAGED_OLD = lineup(AVERAGED_METRIC, [("A", 50.0), ("B", 50.0)])

AVERAGED_SWAP_MESSAGE = (
    "🚨 **ETR/FL Averaged Opto** · 1 swap ↗ 105.0 (+5.0)\n"
    "-# ETR n/a · FL n/a\n"
    "```diff\n"
    "  POS PLAYER  TM SAL  PTS\n"
    "  PG  A       T  5.0 50.0\n"
    "+ SG  D       T  5.1 55.0\n"
    "\n"
    "- SG  B       T  5.1 50.0\n"
    "```"
    "\n───\n```diff\n+ IN  D\n- OUT B\n```"
)


@pytest.fixture(autouse=True)
def temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")
