"""The compact Swap/Move ledger, through the public notification pipeline."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import lineup_notification_rendering as rendering
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import LineupEntry, LineupResult, OptimalLineups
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
ETR_TS = int((FIXED_NOW - timedelta(minutes=1)).timestamp())


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def _entry(name: str, position: str, points: float, team: str = "MIN") -> LineupEntry:
    return lineup_entry(ETR, name, position, points, team=team)


def _notify(
    sender: RecordingSender,
    old: LineupResult,
    new: LineupResult,
    baseline: dict,
    etr_points: dict[str, tuple[float, float]],
    *,
    discord_components_v2: bool = True,
    undelivered: bool = False,
) -> None:
    store = InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": old,
                "last_notified_lineup": old,
                "last_notified_projections": baseline,
                "pending_bootstrap_notification": False,
                "undelivered": undelivered,
                "undelivered_debug_note": None,
            }
        }
    )
    optimal: OptimalLineups = {ETR: new}
    handle_notifications_and_changes(
        optimal,
        cast(WebhookSender, sender),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups={ETR: True},
        send_notifications=True,
        etr_last_updated=FIXED_NOW - timedelta(minutes=1),
        flabs_last_updated=None,
        lineup_notification_delta_threshold=0.0,
        etr_dict=projection_table(etr_points),
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        clock=FixedClock(),
        discord_components_v2=discord_components_v2,
        spreadsheet_id="SHEET",
    )


def _components(sender: RecordingSender) -> list[dict]:
    assert len(sender.components) == 1
    return sender.components[0][0]["components"]


SHEET_BUTTON = {
    "type": 1,
    "components": [
        {"type": 2, "style": 5, "label": "Open Sheet", "url": "https://docs.google.com/spreadsheets/d/SHEET"}
    ],
}


def test_move_chain_out_list_contains_only_the_player_who_left_the_opto() -> None:
    old = opto(ETR, [_entry("Ace", "PG", 40.0), _entry("Bee", "SG", 40.0), _entry("Cee", "G", 40.0)])
    new = opto(ETR, [_entry("Eff", "PG", 42.0), _entry("Ace", "SG", 40.0), _entry("Bee", "G", 40.0)])
    card_sender, text_sender = RecordingSender(), RecordingSender()

    _notify(card_sender, old, new, {}, {})
    _notify(text_sender, old, new, {}, {}, discord_components_v2=False)

    table = (
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "+ PG  Eff     MIN 5.0 42.0\n"
        "  SG  Ace     MIN 5.0 40.0 ↻PG\n"
        "  G   Bee     MIN 5.0 40.0 ↻SG\n"
        "- G   Cee     MIN 5.0 40.0\n"
        "```"
    )
    ledger = "```diff\n+ IN  Eff\n- OUT Cee\n\n↻ MOVE Ace PG → SG\n       Bee SG → G\n```"
    assert card_sender.components == [
        [
            {
                "type": 17,
                "accent_color": 0x57F287,
                "components": [
                    {
                        "type": 10,
                        "content": f"## 122.0 ▲ +2.0\n**ETR Opto** · 1 swap · 2 moves\n-# data updated <t:{ETR_TS}:R>",
                    },
                    {"type": 10, "content": "-# Why: re-optimized (no projection moves among swaps)"},
                    {"type": 10, "content": table},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": ledger},
                    SHEET_BUTTON,
                ],
            }
        ]
    ]
    assert text_sender.messages == [
        "**ETR Opto** · 1 swap · 2 moves ↗ 122.0 (+2.0)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR 1m · FL n/a\n"
        f"{table}\n───\n{ledger}"
    ]


def test_multi_swap_lists_names_and_keeps_the_existing_why_explanation() -> None:
    old = opto(ETR, [_entry("Ace", "PG", 40.0), _entry("Ellis", "SG", 40.0), _entry("Fox", "SF", 40.0)])
    new = opto(
        ETR, [_entry("Ace", "PG", 40.0), _entry("Barrett", "SG", 46.0, "TOR"), _entry("Gray", "SF", 41.0, "BOS")]
    )
    sender = RecordingSender()

    _notify(sender, old, new, {"Barrett": {"points": 40.0, "minutes": 28}}, {"Barrett": (46.4, 32)})

    assert _components(sender) == [
        {"type": 10, "content": f"## 🚨 127.0 ▲ +7.0\n**ETR Opto** · 2 swaps\n-# data updated <t:{ETR_TS}:R>"},
        {"type": 10, "content": "-# Why: Barrett +6.4 (+4 min)"},
        {
            "type": 10,
            "content": "```diff\n  POS PLAYER   TM  SAL  PTS\n  PG  Ace      MIN 5.0 40.0\n+ SG  Barrett  TOR 5.0 46.0\n- SG  Ellis    MIN 5.0 40.0\n+ SF  Gray     BOS 5.0 41.0\n- SF  Fox      MIN 5.0 40.0\n```",
        },
        {"type": 14, "divider": True, "spacing": 1},
        {"type": 10, "content": "```diff\n+ IN  Barrett · Gray\n- OUT Ellis · Fox\n```"},
        SHEET_BUTTON,
    ]


def test_move_only_retry_has_neutral_moves_without_empty_swap_groups() -> None:
    old = opto(ETR, [_entry("Ace", "PG", 40.0), _entry("Bee", "SG", 40.0)])
    new = opto(ETR, [_entry("Bee", "PG", 41.0), _entry("Ace", "SG", 40.0)])
    sender = RecordingSender()

    _notify(sender, old, new, {"Bee": {"points": 40.0, "minutes": 30}}, {"Bee": (41.0, 30)}, undelivered=True)

    assert _components(sender) == [
        {"type": 10, "content": f"## 81.0 ▲ +1.0\n**ETR Opto** · 2 moves\n-# data updated <t:{ETR_TS}:R>"},
        {"type": 10, "content": "-# Why: Bee +1.0"},
        {
            "type": 10,
            "content": "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Bee     MIN 5.0 41.0 ↻SG\n  SG  Ace     MIN 5.0 40.0 ↻PG\n```",
        },
        {"type": 14, "divider": True, "spacing": 1},
        {"type": 10, "content": "```diff\n↻ MOVE Bee SG → PG\n       Ace PG → SG\n```"},
        SHEET_BUTTON,
    ]


def test_projection_only_retry_has_no_separator_or_ledger() -> None:
    old = opto(ETR, [_entry("Ace", "PG", 40.0)])
    new = opto(ETR, [_entry("Ace", "PG", 42.0)])
    sender = RecordingSender()

    _notify(sender, old, new, {"Ace": {"points": 40.0, "minutes": 30}}, {"Ace": (42.0, 30)}, undelivered=True)

    assert _components(sender) == [
        {"type": 10, "content": f"## 42.0 ▲ +2.0\n**ETR Opto**\n-# data updated <t:{ETR_TS}:R>"},
        {"type": 10, "content": "-# Why: Ace +2.0"},
        {"type": 10, "content": "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 42.0\n```"},
        SHEET_BUTTON,
    ]


def test_ledger_uses_the_same_configured_shortcuts_as_the_table_and_why(tmp_path: Path, monkeypatch) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text(json.dumps({"Giannis Antetokounmpo": "Greek", "Nikola Jokic": "Joker"}))
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    old = opto(ETR, [_entry("Nikola Jokic", "C", 50.0)])
    new = opto(ETR, [_entry("Giannis Antetokounmpo", "C", 52.0, "MIL")])
    sender = RecordingSender()

    try:
        _notify(
            sender,
            old,
            new,
            {"Giannis Antetokounmpo": {"points": 48.0, "minutes": 30}},
            {"Giannis Antetokounmpo": (52.0, 30)},
            discord_components_v2=False,
        )

        assert sender.messages == [
            "**ETR Opto** · 1 swap ↗ 52.0 (+2.0)\n"
            "-# Why: Greek +4.0 · ETR 1m · FL n/a\n"
            "```diff\n  POS PLAYER  TM  SAL  PTS\n+ C   Greek   MIL 5.0 52.0\n- C   Joker   MIN 5.0 50.0\n```\n"
            "───\n```diff\n+ IN  Greek\n- OUT Joker\n```"
        ]
    finally:
        rendering._load_name_shortcuts.cache_clear()
