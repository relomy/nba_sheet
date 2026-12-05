"""Top-N structure notifications as Components V2 cards, through the notifications entry point."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import cast

from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import EtrTopNAnalysis
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    InMemoryTopNNotificationStateStore,
    RecordingSender,
    quiet_notification_settings,
)

BLURPLE = 0x5865F2

# (name, team, position, appearances)
Player = tuple[str, str, str, int]


def _analysis(players: list[Player], *, requested: int = 5, found: int | None = None) -> EtrTopNAnalysis:
    """An ETR Top-N analysis whose tiers follow from appearances (Must from 3 lineups)."""
    found = requested if found is None else found
    must_min = 3
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": requested,
            "found_count": found,
            "min_lineup_diff": 2,
            "must_have_min_appearances": must_min,
            "core_locks": [n for n, _, _, a in players if a == requested],
            "must_haves": [n for n, _, _, a in players if must_min <= a < requested],
            "strong_pool": [n for n, _, _, a in players if 2 <= a < must_min],
            "exposures": [
                {
                    "name": name,
                    "team": team,
                    "position": position,
                    "appearances": appearances,
                    "exposure_pct": round(appearances / found * 100.0, 1),
                    "avg_points": 50.0 - index,
                }
                for index, (name, team, position, appearances) in enumerate(players)
            ],
            "ranked_lineups": [],
            "warning": None,
        },
    )


def _seed(players: list[Player], *, requested: int = 5, found: int | None = None) -> InMemoryTopNNotificationStateStore:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = topn_state.normalize_topn_snapshot(
        _analysis(players, requested=requested, found=found)
    )
    state["last_topn_alert_sent_at"] = datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)
    return InMemoryTopNNotificationStateStore(state)


def _notify(
    sender: RecordingSender,
    topn_store: InMemoryTopNNotificationStateStore,
    analysis: EtrTopNAnalysis,
    *,
    discord_components_v2: bool = True,
) -> None:
    handle_notifications_and_changes(
        {"ETR DK Points": {}},
        cast(WebhookSender, sender),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        settings=quiet_notification_settings(
            notify_lineups={"ETR DK Points": False},
            send_notifications=True,
            discord_components_v2=discord_components_v2,
            spreadsheet_id="SHEET",
            topn=TopNNotificationSettings(exposure_move_threshold=5.0, stabilization_runs=2),
        ),
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        state_store=InMemoryNotificationStateStore(),
        topn_state_store=topn_store,
        clock=FixedClock(),
        etr_topn_analysis=analysis,
    )


def test_tier_promotion_and_demotion_with_risers_and_fallers() -> None:
    topn_store = _seed([("Beta", "MIN", "SG", 5), ("Alpha", "MIN", "PG", 5), ("Gamma", "DEN", "C", 2)])
    sender = RecordingSender()

    _notify(
        sender, topn_store, _analysis([("Beta", "MIN", "SG", 5), ("Gamma", "DEN", "C", 4), ("Alpha", "MIN", "PG", 3)])
    )

    assert sender.components == [
        [
            {
                "type": 17,
                "accent_color": BLURPLE,
                "components": [
                    {
                        "type": 10,
                        "content": "### Top-5 · 5/5 · min diff 2\n"
                        "**Core** Beta\n"
                        "**Must** Gamma ▲ was Pool · Alpha ▼ was Core",
                    },
                    {
                        "type": 10,
                        "content": "```diff\n+ Gamma DEN C  ■■■■□ 2→4\n- Alpha MIN PG ■■■□□ 5→3\n```",
                    },
                ],
            }
        ]
    ]
    assert sender.messages == []


def _card(header_and_tiers: str, movers: str | None = None) -> list[list[dict]]:
    components = [{"type": 10, "content": header_and_tiers}]
    if movers is not None:
        components.append({"type": 10, "content": f"```diff\n{movers}\n```"})
    return [[{"type": 17, "accent_color": BLURPLE, "components": components}]]


def test_empty_tier_is_left_out_and_a_new_player_has_no_note() -> None:
    topn_store = _seed([("Alpha", "MIN", "PG", 5), ("Beta", "DEN", "C", 2)])
    sender = RecordingSender()

    _notify(
        sender, topn_store, _analysis([("Alpha", "MIN", "PG", 4), ("Beta", "DEN", "C", 3), ("Cee", "BOS", "SF", 2)])
    )

    assert sender.components == _card(
        "### Top-5 · 5/5 · min diff 2\n**Must** Alpha ▼ was Core · Beta ▲ was Pool\n**Pool** Cee",
        "+ Cee   BOS SF ■■□□□ 0→2\n+ Beta  DEN C  ■■■□□ 2→3\n- Alpha MIN PG ■■■■□ 5→4",
    )


def test_found_below_requested_keeps_both_counts() -> None:
    topn_store = _seed([("Alpha", "MIN", "PG", 5), ("Beta", "DEN", "C", 2)])
    sender = RecordingSender()

    _notify(sender, topn_store, _analysis([("Alpha", "MIN", "PG", 3), ("Beta", "DEN", "C", 3)], found=3))

    assert sender.components == _card(
        "### Top-5 · 3/5 · min diff 2\n**Must** Alpha ▼ was Core · Beta ▲ was Pool",
        "+ Beta DEN C ■■■□□ 2→3",
    )


def test_requested_above_five_scales_mover_counts() -> None:
    topn_store = _seed([("Alpha", "MIN", "PG", 7), ("Beta", "DEN", "C", 3)], requested=7)
    sender = RecordingSender()

    _notify(sender, topn_store, _analysis([("Alpha", "MIN", "PG", 6), ("Beta", "DEN", "C", 7)], requested=7))

    assert sender.components == _card(
        "### Top-7 · 7/7 · min diff 2\n**Core** Beta ▲ was Must\n**Must** Alpha ▼ was Core",
        "+ Beta  DEN C  ■■■■■ 3→7/7\n- Alpha MIN PG ■■■■□ 7→6/7",
    )


SCENARIO_TEXT = (
    "```diff\n"
    "Top-5 · 5/5 · min diff 2\n"
    "CORE Beta\n"
    "MUST Gamma ▲·Alpha ▼\n"
    "+ Gamma DEN C  ■■■■□ 2→4\n"
    "- Alpha MIN PG ■■■□□ 5→3\n"
    "```"
)
BASELINE = [("Beta", "MIN", "SG", 5), ("Alpha", "MIN", "PG", 5), ("Gamma", "DEN", "C", 2)]
CURRENT = [("Beta", "MIN", "SG", 5), ("Gamma", "DEN", "C", 4), ("Alpha", "MIN", "PG", 3)]


def _saved_snapshot_players(topn_store: InMemoryTopNNotificationStateStore) -> set[str]:
    snapshot = topn_store.load()["last_sent_topn_snapshot"]
    return {row["name"] for row in snapshot["exposures"] if row["appearances"] == 4}


def test_failed_card_is_resent_as_the_exact_stage_1_text_and_state_is_saved(caplog) -> None:
    topn_store = _seed(BASELINE)
    sender = RecordingSender(fail_on_calls=(1,))

    with caplog.at_level(logging.WARNING):
        _notify(sender, topn_store, _analysis(CURRENT))

    assert sender.messages == [SCENARIO_TEXT]
    assert "Components V2 send failed; falling back to text. notification=Top-N error=send 1 failed" in caplog.text
    assert _saved_snapshot_players(topn_store) == {"Gamma"}


def test_card_and_text_both_failing_leaves_top_n_state_unsaved(caplog) -> None:
    topn_store = _seed(BASELINE)
    sender = RecordingSender(fail_on_calls=(1, 2))

    with caplog.at_level(logging.ERROR):
        _notify(sender, topn_store, _analysis(CURRENT))

    assert sender.messages == []
    assert "NOTIFICATION_FAILURE notification=Top-N error=send 2 failed" in caplog.text
    assert _saved_snapshot_players(topn_store) == set()


def test_with_the_switch_off_only_the_text_is_sent() -> None:
    topn_store = _seed(BASELINE)
    sender = RecordingSender()

    _notify(sender, topn_store, _analysis(CURRENT), discord_components_v2=False)

    assert sender.messages == [SCENARIO_TEXT]
    assert sender.components == []
    assert sender.failed_components == []
