"""ETR's lineup notification and a Top-N update sent in the same run, through the notifications entry point."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import EtrTopNAnalysis, LineupEntry, LineupResult, MetricNotificationState, OptimalLineups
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
FL = "FL DK Points"

GREEN = 0x57F287
BLURPLE = 0x5865F2
ETR_UPDATED = FIXED_NOW - timedelta(minutes=1)
FL_UPDATED = FIXED_NOW - timedelta(hours=2)
ETR_TS = int(ETR_UPDATED.timestamp())

OLD_PAIR = opto(ETR, [lineup_entry(ETR, "Ace", "PG", 50.0), lineup_entry(ETR, "Bee", "SG", 50.0, salary=5100)])
NEW_PAIR = opto(ETR, [lineup_entry(ETR, "Ace", "PG", 50.0), lineup_entry(ETR, "Cee", "SG", 52.0, salary=5100)])
PAIR_TABLE = "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 52.0\n\n- SG  Bee     MIN 5.1 50.0\n```"

ETR_CONTAINER = {
    "type": 17,
    "accent_color": GREEN,
    "components": [
        {"type": 10, "content": f"## 102.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"},
        {"type": 10, "content": "-# Why: re-optimized (no projection moves among swaps)"},
        {"type": 10, "content": PAIR_TABLE},
        {"type": 14, "divider": True, "spacing": 1},
        {"type": 10, "content": "```diff\n+ IN  Cee\n- OUT Bee\n```"},
        {
            "type": 1,
            "components": [
                {"type": 2, "style": 5, "label": "Open Sheet", "url": "https://docs.google.com/spreadsheets/d/SHEET"}
            ],
        },
    ],
}
ETR_TEXT = (
    "**ETR Opto** · 1 swap ↗ 102.0 (+2.0)\n"
    "-# Why: re-optimized (no projection moves among swaps) · ETR 1m · FL 2h\n"
    f"{PAIR_TABLE}\n───\n```diff\n+ IN  Cee\n- OUT Bee\n```"
)

# (name, team, position, appearances)
Player = tuple[str, str, str, int]
TOPN_BASELINE: list[Player] = [("Beta", "MIN", "SG", 5), ("Alpha", "MIN", "PG", 5), ("Gamma", "DEN", "C", 2)]
TOPN_CURRENT: list[Player] = [("Beta", "MIN", "SG", 5), ("Gamma", "DEN", "C", 4), ("Alpha", "MIN", "PG", 3)]
TOPN_CONTAINER = {
    "type": 17,
    "accent_color": BLURPLE,
    "components": [
        {
            "type": 10,
            "content": "### Top-5 · 5/5 · min diff 2\n**Core** Beta\n**Must** Gamma ▲ was Pool · Alpha ▼ was Core",
        },
        {"type": 10, "content": "```diff\n+ Gamma DEN C  ■■■■□ 2→4\n- Alpha MIN PG ■■■□□ 5→3\n```"},
    ],
}
TOPN_TEXT = (
    "```diff\n"
    "Top-5 · 5/5 · min diff 2\n"
    "CORE Beta\n"
    "MUST Gamma ▲·Alpha ▼\n"
    "+ Gamma DEN C  ■■■■□ 2→4\n"
    "- Alpha MIN PG ■■■□□ 5→3\n"
    "```"
)


def _analysis(players: list[Player]) -> EtrTopNAnalysis:
    """A Top-5 analysis whose tiers follow from appearances (Must from 3 lineups)."""
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": 5,
            "found_count": 5,
            "min_lineup_diff": 2,
            "must_have_min_appearances": 3,
            "core_locks": [n for n, _, _, a in players if a == 5],
            "must_haves": [n for n, _, _, a in players if 3 <= a < 5],
            "strong_pool": [n for n, _, _, a in players if 2 <= a < 3],
            "exposures": [
                {
                    "name": name,
                    "team": team,
                    "position": position,
                    "appearances": appearances,
                    "exposure_pct": appearances * 20.0,
                    "avg_points": 50.0 - index,
                }
                for index, (name, team, position, appearances) in enumerate(players)
            ],
            "ranked_lineups": [],
            "warning": None,
        },
    )


def _seed_topn(previous: list[Player] = TOPN_BASELINE) -> InMemoryTopNNotificationStateStore:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = topn_state.normalize_topn_snapshot(_analysis(previous))
    state["last_topn_alert_sent_at"] = datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)
    return InMemoryTopNNotificationStateStore(state)


def _topn_sent(topn_store: InMemoryTopNNotificationStateStore) -> bool:
    """Whether the saved Top-N state moved on to the current analysis (Gamma at 4 appearances)."""
    snapshot = topn_store.load()["last_sent_topn_snapshot"]
    return any(row["name"] == "Gamma" and row["appearances"] == 4 for row in snapshot["exposures"])


def _state(lineup: LineupResult, projections: dict[str, tuple[float, float]] | None = None) -> MetricNotificationState:
    return {
        "current_lineup": lineup,
        "last_notified_lineup": lineup,
        "last_notified_projections": {
            name: {"points": points, "minutes": minutes} for name, (points, minutes) in (projections or {}).items()
        },
        "pending_bootstrap_notification": False,
        "undelivered": False,
        "undelivered_debug_note": None,
    }


def _notify(
    sender: RecordingSender,
    store: InMemoryNotificationStateStore,
    topn_store: InMemoryTopNNotificationStateStore,
    optimal_lineups: OptimalLineups,
    *,
    notify_etr: bool = True,
    discord_components_v2: bool = True,
    etr_points: dict[str, tuple[float, float]] | None = None,
    topn_current: list[Player] = TOPN_CURRENT,
    required_players: list[str] | None = None,
    ignored_players: list[str] | None = None,
) -> None:
    handle_notifications_and_changes(
        optimal_lineups,
        cast(WebhookSender, sender),
        required_players=required_players or [],
        ignored_players=ignored_players or [],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        settings=quiet_notification_settings(
            notify_lineups={ETR: notify_etr, FL: True},
            send_notifications=True,
            discord_components_v2=discord_components_v2,
            spreadsheet_id="SHEET",
            topn=TopNNotificationSettings(exposure_move_threshold=5.0, stabilization_runs=2),
        ),
        etr_last_updated=ETR_UPDATED,
        flabs_last_updated=FL_UPDATED,
        etr_dict=projection_table(etr_points or {}),
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        topn_state_store=topn_store,
        clock=FixedClock(),
        etr_topn_analysis=_analysis(topn_current),
    )


def test_etr_and_top_n_sending_in_one_run_go_as_one_message() -> None:
    topn_store = _seed_topn()
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR)})

    _notify(sender, store, topn_store, {ETR: NEW_PAIR})

    assert sender.components == [[ETR_CONTAINER, TOPN_CONTAINER]]
    assert sender.messages == []
    assert store.load()[ETR]["last_notified_lineup"] == NEW_PAIR
    assert _topn_sent(topn_store)


def test_top_n_goes_alone_when_etr_does_not_send() -> None:
    topn_store = _seed_topn()
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(NEW_PAIR)})

    _notify(sender, store, topn_store, {ETR: NEW_PAIR})

    assert sender.components == [[TOPN_CONTAINER]]
    assert sender.messages == []
    assert _topn_sent(topn_store)


def test_top_n_goes_alone_when_etr_notifications_are_disabled() -> None:
    topn_store = _seed_topn()
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR)})

    _notify(sender, store, topn_store, {ETR: NEW_PAIR}, notify_etr=False)

    assert sender.components == [[TOPN_CONTAINER]]
    assert _topn_sent(topn_store)


def test_only_etr_carries_top_n() -> None:
    topn_store = _seed_topn()
    sender = RecordingSender()
    fl_old = opto(FL, [lineup_entry(FL, "Ace", "PG", 50.0), lineup_entry(FL, "Bee", "SG", 50.0, salary=5100)])
    fl_new = opto(FL, [lineup_entry(FL, "Ace", "PG", 50.0), lineup_entry(FL, "Cee", "SG", 52.0, salary=5100)])
    store = InMemoryNotificationStateStore({ETR: _state(NEW_PAIR), FL: _state(fl_old)})

    _notify(sender, store, topn_store, {ETR: NEW_PAIR, FL: fl_new})

    assert [len(payload) for payload in sender.components] == [1, 1]
    assert sender.components[1] == [TOPN_CONTAINER]


def test_failed_combined_send_falls_back_to_both_texts(caplog: pytest.LogCaptureFixture) -> None:
    topn_store = _seed_topn()
    sender = RecordingSender(fail_on_calls=(1,))
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR)})

    caplog.set_level(logging.WARNING)
    _notify(sender, store, topn_store, {ETR: NEW_PAIR})

    assert sender.failed_components == [[ETR_CONTAINER, TOPN_CONTAINER]]
    assert sender.messages == [ETR_TEXT, TOPN_TEXT]
    assert [r.getMessage() for r in caplog.records if "Components V2" in r.getMessage()] == [
        "Components V2 send failed; falling back to text. notification=ETR DK Points+Top-N error=send 1 failed"
    ]
    saved = store.load()[ETR]
    assert saved["last_notified_lineup"] == NEW_PAIR
    assert saved["undelivered"] is False
    assert _topn_sent(topn_store)


def test_failed_combined_send_and_etr_text_leave_only_etr_undelivered(caplog: pytest.LogCaptureFixture) -> None:
    topn_store = _seed_topn()
    sender = RecordingSender(fail_on_calls=(1, 2))
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR)})

    caplog.set_level(logging.ERROR)
    _notify(sender, store, topn_store, {ETR: NEW_PAIR})

    assert sender.failed_messages == [ETR_TEXT]
    assert sender.messages == [TOPN_TEXT]
    assert [r.getMessage() for r in caplog.records if "NOTIFICATION_FAILURE" in r.getMessage()] == [
        "NOTIFICATION_FAILURE notification=ETR DK Points error=send 2 failed"
    ]
    saved = store.load()[ETR]
    assert saved["last_notified_lineup"] == OLD_PAIR
    assert saved["current_lineup"] == NEW_PAIR
    assert saved["undelivered"] is True
    assert _topn_sent(topn_store)


def test_failed_combined_send_and_top_n_text_leave_top_n_state_unsaved(caplog: pytest.LogCaptureFixture) -> None:
    topn_store = _seed_topn()
    sender = RecordingSender(fail_on_calls=(1, 3))
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR)})

    caplog.set_level(logging.ERROR)
    _notify(sender, store, topn_store, {ETR: NEW_PAIR})

    assert sender.messages == [ETR_TEXT]
    assert sender.failed_messages == [TOPN_TEXT]
    assert [r.getMessage() for r in caplog.records if "NOTIFICATION_FAILURE" in r.getMessage()] == [
        "NOTIFICATION_FAILURE notification=Top-N error=send 3 failed"
    ]
    saved = store.load()[ETR]
    assert saved["last_notified_lineup"] == NEW_PAIR
    assert saved["undelivered"] is False
    assert not _topn_sent(topn_store)


def test_switch_off_sends_etr_and_top_n_as_separate_texts() -> None:
    topn_store = _seed_topn()
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR)})

    _notify(sender, store, topn_store, {ETR: NEW_PAIR}, discord_components_v2=False)

    assert sender.components == []
    assert sender.failed_components == []
    assert sender.messages == [ETR_TEXT, TOPN_TEXT]
    assert _topn_sent(topn_store)


def _walk(components: list[dict]) -> list[dict]:
    found: list[dict] = []
    for component in components:
        found.append(component)
        found.extend(_walk(component.get("components", [])))
        if "accessory" in component:
            found.extend(_walk([component["accessory"]]))
    return found


HEAVY_SLOTS = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
HEAVY_TEAMS = ["GSW", "NYK", "BOS", "NOP", "SAS", "UTA", "WAS", "LAL"]
HEAVY_OLD = ["Gilgeous-Alexander", "Antetokounmpo", "Wembanyama", "Ace", "Bee", "Dee", "Eff", "Gee"]
HEAVY_NEW = ["Nwankwo-Onyekachukwu", "Jalen Williams", "Jaylin Williams", "Ace", "Bee", "Dee", "Eff", "Gee"]
TOPN_NAMES = [f"Player Number{index}" for index in range(12)]


def _heavy_lineup(names: list[str], base_points: float) -> LineupResult:
    """A full eight-slot Opto whose games all tip off an hour after the run."""
    tip = FIXED_NOW + timedelta(hours=1)
    tip_fields = {"TipoffUtc": tip.strftime("%Y-%m-%dT%H:%M:%SZ"), "TipoffSortKey": str(int(tip.timestamp()))}
    entries = [
        cast(LineupEntry, {**lineup_entry(ETR, name, slot, base_points + i, team=team, minutes=34.0), **tip_fields})
        for i, (name, slot, team) in enumerate(zip(names, HEAVY_SLOTS, HEAVY_TEAMS, strict=True))
    ]
    return opto(ETR, entries)


def _topn_players(appearances: list[int]) -> list[Player]:
    return [(name, "MIL", "PF/C", count) for name, count in zip(TOPN_NAMES, appearances, strict=True)]


def test_heaviest_combined_message_stays_within_discord_limits() -> None:
    """A three-Swap ETR card with a compact ledger and the Lock line, plus a full Top-N card with seven movers.

    The sender fails the test past 40 components or 4,000 Text Display characters.
    """
    topn_store = _seed_topn(_topn_players([5, 5, 5, 4, 4, 3, 3, 2, 2, 2, 0, 0]))
    sender = RecordingSender()
    store = InMemoryNotificationStateStore(
        {ETR: _state(_heavy_lineup(HEAVY_OLD, 40.0), {name: (30.0, 28.0) for name in HEAVY_OLD + HEAVY_NEW})}
    )

    _notify(
        sender,
        store,
        topn_store,
        {ETR: _heavy_lineup(HEAVY_NEW, 42.0)},
        etr_points={name: (40.0 + i, 34.0) for i, name in enumerate(HEAVY_NEW + HEAVY_OLD[:3])},
        topn_current=_topn_players([2, 3, 5, 5, 2, 5, 4, 4, 3, 5, 5, 4]),
        required_players=["Ace", "Bee"],
        ignored_players=["Antetokounmpo", "Zed"],
    )

    [[etr_card, topn_card]] = sender.components
    etr_parts = _walk([etr_card])
    assert [part["type"] for part in etr_parts].count(9) == 0
    assert "lock <t:" in etr_parts[1]["content"]
    assert topn_card["accent_color"] == BLURPLE
    assert topn_card["components"][1]["content"].count("\n") == 9
    assert len(_walk([etr_card, topn_card])) == 11  # of the 40 allowed
