"""Shared builders for the lineup card tests (ticket #87)."""

from __future__ import annotations

from datetime import timedelta
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import LineupEntry, LineupResult, MetricNotificationState, OptimalLineups
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
    projection_table,
)

ETR = "ETR DK Points"
AVERAGED = "Averaged DK Points"

GREEN = 0x57F287
RED = 0xED4245
GREY = 0x95A5A6

ETR_UPDATED = FIXED_NOW - timedelta(minutes=1)
FL_UPDATED = FIXED_NOW - timedelta(hours=2)
ETR_TS = int(ETR_UPDATED.timestamp())
FL_TS = int(FL_UPDATED.timestamp())

SHEET_BUTTON = {
    "type": 1,
    "components": [
        {"type": 2, "style": 5, "label": "Open Sheet", "url": "https://docs.google.com/spreadsheets/d/SHEET"}
    ],
}


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def card_entry(metric: str, name: str, position: str, points: float, salary: int = 5000) -> LineupEntry:
    return lineup_entry(metric, name, position, points, salary=salary)


def stored_state(
    lineup: LineupResult, *, projections: dict | None = None, last_notified: bool = True, undelivered: bool = False
) -> MetricNotificationState:
    return {
        "current_lineup": lineup,
        "last_notified_lineup": lineup if last_notified else None,
        "last_notified_projections": projections,
        "pending_bootstrap_notification": False,
        "undelivered": undelivered,
        "undelivered_debug_note": None,
    }


def notify(
    sender: RecordingSender,
    store: InMemoryNotificationStateStore,
    optimal_lineups: OptimalLineups,
    *,
    etr_points: dict[str, tuple[float, float]] | None = None,
    threshold: float = 0.0,
    discord_components_v2: bool = True,
    required_players: list[str] | None = None,
    ignored_players: list[str] | None = None,
    spreadsheet_id: str = "SHEET",
) -> None:
    handle_notifications_and_changes(
        optimal_lineups,
        cast(WebhookSender, sender),
        required_players=required_players or [],
        ignored_players=ignored_players or [],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups={ETR: True, AVERAGED: True},
        send_notifications=True,
        etr_last_updated=ETR_UPDATED,
        flabs_last_updated=FL_UPDATED,
        lineup_notification_delta_threshold=threshold,
        etr_dict=projection_table(etr_points or {}),
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        clock=FixedClock(),
        discord_components_v2=discord_components_v2,
        spreadsheet_id=spreadsheet_id,
    )


OLD_PAIR = opto(ETR, [card_entry(ETR, "Ace", "PG", 50.0), card_entry(ETR, "Bee", "SG", 50.0, 5100)])
NEW_PAIR = opto(ETR, [card_entry(ETR, "Ace", "PG", 50.0), card_entry(ETR, "Cee", "SG", 52.0, 5100)])
PAIR_TABLE = "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 52.0\n\n- SG  Bee     MIN 5.1 50.0\n```"


def text_block(content: str) -> dict:
    return {"type": 10, "content": content}
