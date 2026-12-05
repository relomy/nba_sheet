"""Shared builders and fakes for the lineup ledger mobile-limits tests (ticket #67)."""

from __future__ import annotations

import copy
import json
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest
import requests
from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import EtrTopNAnalysis, LineupResult
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    FixedClock,
    InMemoryNotificationStateStore,
    InMemoryTopNNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
    projection_table,
    quiet_notification_settings,
)

ETR = "ETR DK Points"


SLOTS = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]


def ledger_lineup(names: list[str], points: float) -> LineupResult:
    return opto(ETR, [lineup_entry(ETR, name, slot, points) for name, slot in zip(names, SLOTS, strict=True)])


def card_texts(card: dict) -> list[str]:
    return [part["content"] for part in card["components"] if part["type"] == 10]


def table_and_ledger(sender: RecordingSender) -> tuple[str, str]:
    if sender.messages:
        [text] = sender.messages
        table, ledger = text.split("───\n")
        return "```diff\n" + table.split("```diff\n", 1)[1].rstrip(), ledger
    [[card]] = sender.components
    contents = card_texts(card)
    return contents[-2], contents[-1]


def assert_delivered(store: InMemoryNotificationStateStore, new: LineupResult) -> None:
    saved = store.load()[ETR]
    assert (saved["last_notified_lineup"], saved["undelivered"]) == (new, False)


def notify(
    sender: RecordingSender | WebhookSender,
    old: LineupResult,
    new: LineupResult,
    *,
    cards: bool = True,
    store: InMemoryNotificationStateStore | None = None,
    undelivered: bool = False,
    analysis: EtrTopNAnalysis | None = None,
    topn_store: InMemoryTopNNotificationStateStore | None = None,
    projections: dict[str, tuple[float, float]] | None = None,
    required: list[str] | None = None,
    ignored: list[str] | None = None,
) -> InMemoryNotificationStateStore:
    store = store or InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": old,
                "last_notified_lineup": old,
                "last_notified_projections": {name: {"points": 40.0, "minutes": 30.0} for name in (projections or {})},
                "pending_bootstrap_notification": False,
                "undelivered": undelivered,
                "undelivered_debug_note": None,
            }
        }
    )
    handle_notifications_and_changes(
        {ETR: new},
        cast(WebhookSender, sender),
        required_players=required or [],
        ignored_players=ignored or [],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        settings=quiet_notification_settings(
            notify_lineups={ETR: True},
            send_notifications=True,
            lineup_notification_delta_threshold=0.0,
            discord_components_v2=cards,
            spreadsheet_id="SHEET",
            topn=TopNNotificationSettings(stabilization_runs=1),
        ),
        etr_last_updated=FIXED_NOW - timedelta(minutes=1),
        flabs_last_updated=None,
        etr_dict=projection_table(projections or {}),
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        topn_state_store=_topn_store_or_empty(topn_store),
        clock=FixedClock(),
        etr_topn_analysis=analysis,
    )
    return store


def topn_analysis(counts: list[int]) -> EtrTopNAnalysis:
    names = [f"Top{index:02d}abcdefghijklmnopqrstuvwxy" for index in range(24)]
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": 20,
            "found_count": 20,
            "min_lineup_diff": 2,
            "must_have_min_appearances": 15,
            "core_locks": [name for name, count in zip(names, counts, strict=True) if count == 20],
            "must_haves": [name for name, count in zip(names, counts, strict=True) if 15 <= count < 20],
            "strong_pool": [name for name, count in zip(names, counts, strict=True) if 5 <= count < 15],
            "exposures": [
                {
                    "name": name,
                    "team": "MIL",
                    "position": "PF/C",
                    "appearances": count,
                    "exposure_pct": count * 5.0,
                    "avg_points": 50.0,
                }
                for name, count in zip(names, counts, strict=True)
            ],
            "ranked_lineups": [],
            "warning": None,
        },
    )


def _topn_store_or_empty(store: InMemoryTopNNotificationStateStore | None) -> InMemoryTopNNotificationStateStore:
    return InMemoryTopNNotificationStateStore() if store is None else store


def seed_topn(store: InMemoryTopNNotificationStateStore | None = None) -> InMemoryTopNNotificationStateStore:
    """Save the baseline Top-N state into ``store`` (a new store when ``None``) and return it."""
    store = _topn_store_or_empty(store)
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = topn_state.normalize_topn_snapshot(topn_analysis([6] * 8 + [20] * 8 + [15] * 8))
    state["last_topn_alert_sent_at"] = FIXED_NOW - timedelta(hours=1)
    store.save(state)
    return store


def block_starting(contents: list[str], prefix: str) -> str:
    return next(content for content in contents if content.startswith(prefix))


def stress_names(prefix: str, count: int, wide: bool) -> list[str]:
    return [
        f"{prefix}{index}" + ("界" * 20 if wide and index >= 2 else "abcdefghijklmnopqrstuvwxyzab")
        for index in range(count)
    ]


def attributed_stress_run(
    sender: RecordingSender | WebhookSender,
    *,
    swaps: int = 8,
    cards: bool = True,
    store: InMemoryNotificationStateStore | None = None,
    wide: bool = False,
    topn_store: InMemoryTopNNotificationStateStore | None = None,
) -> tuple[LineupResult, EtrTopNAnalysis, InMemoryNotificationStateStore]:
    # 32-column names fill roster rows; synthetic numbers stress all numeric columns.
    old_names = stress_names("Old", 8, wide)
    incoming = stress_names("New", swaps, wide)
    new_names = incoming + old_names[: 8 - swaps] if swaps else old_names[1:] + old_names[:1]
    old, new = ledger_lineup(old_names, 40.0), ledger_lineup(new_names, 1039.9)
    tip = FIXED_NOW + timedelta(hours=1)
    for entry in new["Lineup"]:
        entry.update({"Salary": 15000, "Tipoff (ET)": "2026-03-22 19:00", "TipoffSortKey": str(int(tip.timestamp()))})
    projections = {name: (1039.9 if name in new_names else -959.9, 129.5) for name in old_names + incoming}
    analysis = topn_analysis([20] * 8 + [15] * 8 + [6] * 8)
    store = notify(
        sender,
        old,
        new,
        cards=cards,
        store=store,
        undelivered=True,
        analysis=analysis,
        topn_store=seed_topn(topn_store),
        projections=projections,
        required=new_names[:2],
        ignored=old_names[:2] if wide else old_names[-2:],
    )
    return new, analysis, store


def assert_stress_attribution(ledger: str, swaps: int) -> None:
    lines = ledger.splitlines()
    assert [line for line in lines if line.startswith("+ IN")] == [
        f"+ IN  New{index}abcdefghijklmnopqrstuvwxyzab" for index in range(swaps)
    ]
    assert [line for line in lines if line.startswith("- OUT")] == [
        f"- OUT Old{index}abcdefghijklmnopqrstuvwxyzab" for index in range(8 - swaps, 8)
    ]
    # Player points/minutes deltas are not listed in the ledger.
    assert not [line for line in lines if line.startswith(("+     ", "-     "))]


def captured_webhook(
    monkeypatch: pytest.MonkeyPatch, statuses: tuple[int, ...] = ()
) -> tuple[WebhookSender, list[dict]]:
    payloads: list[dict] = []

    def capture_post(url: str, *, json: dict, timeout: int) -> requests.Response:
        assert url in (
            "https://discord.invalid/capture",
            "https://discord.invalid/capture?with_components=true&wait=true",
        )
        payloads.append(copy.deepcopy(json))
        response = requests.Response()
        response.status_code = statuses[len(payloads) - 1] if len(payloads) <= len(statuses) else 204
        response._content = b"local response"
        response.headers["Retry-After"] = "0"
        return response

    monkeypatch.setattr(requests, "post", capture_post)
    return WebhookSender("https://discord.invalid/capture", chunk_messages=True), payloads


def fallback_chunks() -> list[str]:
    """Expected text chunks of the maximum attributed primary delivered as a fallback."""
    return json.loads((Path(__file__).parent / "fixtures/lineup_ledger_fallback.json").read_text())
