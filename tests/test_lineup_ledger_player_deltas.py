"""Ticket #66: attributed Player deltas through the public notifications pipeline."""

from __future__ import annotations

from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import LineupResult, ProjectionSnapshot, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
    projection_table,
)

ETR = "ETR DK Points"
SHEET_BUTTON = {
    "type": 1,
    "components": [
        {"type": 2, "style": 5, "label": "Open Sheet", "url": "https://docs.google.com/spreadsheets/d/SHEET"}
    ],
}
SWAP_TABLE = "```diff\n  POS PLAYER  TM  SAL  PTS\n+ PG  Eff     MIN 5.0 42.0\n- PG  Ace     MIN 5.0 40.0\n```"

INCOMING_LEDGER = "```diff\n+ IN  Eff\n+     Eff +2.5 (+2 min)\n- OUT Ace\n```"
INCOMING_CARD = [
    [
        {
            "type": 17,
            "accent_color": 0x57F287,
            "components": [
                {"type": 10, "content": "## 42.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated n/a"},
                {"type": 10, "content": SWAP_TABLE},
                {"type": 14, "divider": True, "spacing": 1},
                {"type": 10, "content": INCOMING_LEDGER},
                SHEET_BUTTON,
            ],
        }
    ]
]
INCOMING_TEXT = f"**ETR Opto** · 1 swap ↗ 42.0 (+2.0)\n-# ETR n/a · FL n/a\n{SWAP_TABLE}\n───\n{INCOMING_LEDGER}"


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def _notify(
    sender: RecordingSender,
    baseline: ProjectionSnapshot | None,
    current: ProjectionTable,
    *,
    old: LineupResult | None = None,
    new: LineupResult | None = None,
    cards: bool = True,
    undelivered: bool = False,
    store: InMemoryNotificationStateStore | None = None,
) -> InMemoryNotificationStateStore:
    old = old or opto(ETR, [lineup_entry(ETR, "Ace", "PG", 40.0)])
    new = new or opto(ETR, [lineup_entry(ETR, "Eff", "PG", 42.0)])
    store = store or InMemoryNotificationStateStore(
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
    handle_notifications_and_changes(
        {ETR: new},
        cast(WebhookSender, sender),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups={ETR: True},
        send_notifications=True,
        lineup_notification_delta_threshold=0.0,
        etr_dict=current,
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        clock=FixedClock(),
        discord_components_v2=cards,
        spreadsheet_id="SHEET",
    )
    return store


def test_incoming_player_deltas_explain_the_swap_inside_the_shared_ledger() -> None:
    card_sender, text_sender = RecordingSender(), RecordingSender()
    baseline: ProjectionSnapshot = {"Eff": {"points": 39.5, "minutes": 28.0}}
    current = projection_table({"Eff": (42.0, 30.0)})

    _notify(card_sender, baseline, current)
    _notify(text_sender, baseline, current, cards=False)

    assert card_sender.components == INCOMING_CARD
    assert text_sender.messages == [INCOMING_TEXT]


@pytest.mark.parametrize(
    ("points", "minutes", "detail"),
    [(43.0, 32.0, "+3.0 (+2 min)"), (37.0, 28.0, "−3.0 (−2 min)")],
)
def test_outgoing_player_deltas_belong_below_out_in_cards_and_text(points, minutes, detail) -> None:
    sender, text_sender = RecordingSender(), RecordingSender()
    baseline: ProjectionSnapshot = {"Ace": {"points": 40.0, "minutes": 30.0}}
    current = projection_table({"Ace": (points, minutes)})

    _notify(sender, baseline, current)
    _notify(text_sender, baseline, current, cards=False)

    ledger = f"```diff\n+ IN  Eff\n- OUT Ace\n-     Ace {detail}\n```"
    assert sender.components == [
        [
            {
                "type": 17,
                "accent_color": 0x57F287,
                "components": [
                    {"type": 10, "content": "## 42.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated n/a"},
                    {"type": 10, "content": SWAP_TABLE},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": ledger},
                    SHEET_BUTTON,
                ],
            }
        ]
    ]
    assert text_sender.messages == [
        f"**ETR Opto** · 1 swap ↗ 42.0 (+2.0)\n-# ETR n/a · FL n/a\n{SWAP_TABLE}\n───\n{ledger}"
    ]


@pytest.mark.parametrize(
    ("name", "points", "minutes", "ledger"),
    [
        ("Eff", 40.0, 32.5, "+ IN  Eff\n+     Eff +2.5 min\n- OUT Ace"),
        ("Eff", 40.0, 27.5, "+ IN  Eff\n+     Eff −2.5 min\n- OUT Ace"),
        ("Ace", 40.0, 32.5, "+ IN  Eff\n- OUT Ace\n-     Ace +2.5 min"),
        ("Ace", 40.0, 27.5, "+ IN  Eff\n- OUT Ace\n-     Ace −2.5 min"),
        ("Eff", 37.5, 30.0, "+ IN  Eff\n+     Eff −2.5\n- OUT Ace"),
        ("Ace", 42.5, 30.0, "+ IN  Eff\n- OUT Ace\n-     Ace +2.5"),
    ],
)
def test_independently_available_points_and_minutes_omit_unchanged_values(name, points, minutes, ledger) -> None:
    sender = RecordingSender()
    _notify(
        sender,
        {name: {"points": 40.0, "minutes": 30.0}},
        projection_table({name: (points, minutes)}),
        cards=False,
    )

    assert sender.messages == [
        f"**ETR Opto** · 1 swap ↗ 42.0 (+2.0)\n-# ETR n/a · FL n/a\n{SWAP_TABLE}\n───\n```diff\n{ledger}\n```"
    ]


def test_move_chain_attributes_only_actual_departing_players_below_out() -> None:
    old = opto(ETR, [lineup_entry(ETR, name, pos, 40.0) for name, pos in [("Ace", "PG"), ("Bee", "SG"), ("Cee", "G")]])
    new = opto(
        ETR,
        [
            lineup_entry(ETR, "Eff", "PG", 42.0),
            lineup_entry(ETR, "Ace", "SG", 40.0),
            lineup_entry(ETR, "Bee", "G", 40.0),
        ],
    )
    baseline: ProjectionSnapshot = {name: {"points": 40.0, "minutes": 30.0} for name in ["Ace", "Bee", "Cee", "Eff"]}
    current = projection_table({"Ace": (49.0, 35.0), "Bee": (38.0, 29.0), "Cee": (37.0, 28.0), "Eff": (42.0, 31.0)})
    sender, text_sender = RecordingSender(), RecordingSender()

    _notify(sender, baseline, current, old=old, new=new)
    _notify(text_sender, baseline, current, old=old, new=new, cards=False)

    table = (
        "```diff\n  POS PLAYER  TM  SAL  PTS\n+ PG  Eff     MIN 5.0 42.0\n"
        "  SG  Ace     MIN 5.0 40.0 ↻PG\n  G   Bee     MIN 5.0 40.0 ↻SG\n- G   Cee     MIN 5.0 40.0\n```"
    )
    ledger = (
        "```diff\n+ IN  Eff\n+     Eff +2.0 (+1 min)\n- OUT Cee\n-     Cee −3.0 (−2 min)\n"
        "\n↻ MOVE Ace PG → SG\n       Bee SG → G\n```"
    )
    assert sender.components == [
        [
            {
                "type": 17,
                "accent_color": 0x57F287,
                "components": [
                    {"type": 10, "content": "## 122.0 ▲ +2.0\n**ETR Opto** · 1 swap · 2 moves\n-# data updated n/a"},
                    {"type": 10, "content": table},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": ledger},
                    SHEET_BUTTON,
                ],
            }
        ]
    ]
    assert text_sender.messages == [
        f"**ETR Opto** · 1 swap · 2 moves ↗ 122.0 (+2.0)\n-# ETR n/a · FL n/a\n{table}\n───\n{ledger}"
    ]


def test_multiple_swaps_attribute_each_available_delta_without_hiding_missing_players() -> None:
    old = opto(ETR, [lineup_entry(ETR, name, pos, 40.0) for name, pos in [("Ace", "PG"), ("Bee", "SG"), ("Cee", "SF")]])
    new = opto(
        ETR,
        [
            lineup_entry(ETR, name, pos, points)
            for name, pos, points in [("Eff", "PG", 42.0), ("Gee", "SG", 41.0), ("Hal", "SF", 39.0)]
        ],
    )
    baseline: ProjectionSnapshot = {name: {"points": 40.0, "minutes": 30.0} for name in ["Ace", "Bee", "Cee", "Eff"]}
    baseline["Gee"] = {"points": 43.0, "minutes": 30.0}
    current = projection_table(
        {
            "Ace": (37.0, 30.0),
            "Bee": (40.0, 32.0),
            "Cee": (40.0, 30.0),
            "Eff": (42.0, 31.0),
            "Gee": (41.0, 30.0),
            "Hal": (39.0, 30.0),
        }
    )
    sender, text_sender = RecordingSender(), RecordingSender()

    _notify(sender, baseline, current, old=old, new=new)
    _notify(text_sender, baseline, current, old=old, new=new, cards=False)

    table = (
        "```diff\n  POS PLAYER  TM  SAL  PTS\n+ PG  Eff     MIN 5.0 42.0\n- PG  Ace     MIN 5.0 40.0\n"
        "+ SG  Gee     MIN 5.0 41.0\n- SG  Bee     MIN 5.0 40.0\n+ SF  Hal     MIN 5.0 39.0\n- SF  Cee     MIN 5.0 40.0\n```"
    )
    ledger = (
        "```diff\n+ IN  Eff · Gee · Hal\n+     Eff +2.0 (+1 min)\n+     Gee −2.0\n"
        "- OUT Ace · Bee · Cee\n-     Ace −3.0\n-     Bee +2 min\n```"
    )
    assert sender.components == [
        [
            {
                "type": 17,
                "accent_color": 0x57F287,
                "components": [
                    {"type": 10, "content": "## 122.0 ▲ +2.0\n**ETR Opto** · 3 swaps\n-# data updated n/a"},
                    {"type": 10, "content": table},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": ledger},
                    SHEET_BUTTON,
                ],
            }
        ]
    ]
    assert text_sender.messages == [
        f"**ETR Opto** · 3 swaps ↗ 122.0 (+2.0)\n-# ETR n/a · FL n/a\n{table}\n───\n{ledger}"
    ]


@pytest.mark.parametrize("baseline", [None, {}, {"Eff": {"points": 42.0, "minutes": 30.0}}])
def test_missing_or_unchanged_deltas_keep_roster_lists_without_inventing_detail(baseline) -> None:
    sender = RecordingSender()
    _notify(sender, baseline, projection_table({"Eff": (42.0, 30.0)}), cards=False)

    subtext = (
        "-# ETR n/a · FL n/a"
        if baseline is None
        else "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a"
    )
    assert sender.messages == [
        f"**ETR Opto** · 1 swap ↗ 42.0 (+2.0)\n{subtext}\n{SWAP_TABLE}\n───\n```diff\n+ IN  Eff\n- OUT Ace\n```"
    ]


@pytest.mark.parametrize("cards", [False, True])
def test_no_swap_retry_preserves_why_for_projection_changes_and_moves(cards: bool) -> None:
    old = opto(ETR, [lineup_entry(ETR, "Ace", "PG", 40.0), lineup_entry(ETR, "Bee", "SG", 40.0)])
    new = opto(ETR, [lineup_entry(ETR, "Bee", "PG", 41.0), lineup_entry(ETR, "Ace", "SG", 40.0)])
    sender = RecordingSender()
    _notify(
        sender,
        {"Bee": {"points": 40.0, "minutes": 30.0}},
        projection_table({"Bee": (41.0, 32.0)}),
        old=old,
        new=new,
        cards=cards,
        undelivered=True,
    )

    table = "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Bee     MIN 5.0 41.0 ↻SG\n  SG  Ace     MIN 5.0 40.0 ↻PG\n```"
    ledger = "```diff\n↻ MOVE Bee SG → PG\n       Ace PG → SG\n```"
    if cards:
        assert sender.components == [
            [
                {
                    "type": 17,
                    "accent_color": 0x57F287,
                    "components": [
                        {"type": 10, "content": "## 81.0 ▲ +1.0\n**ETR Opto** · 2 moves\n-# data updated n/a"},
                        {"type": 10, "content": "-# Why: Bee +1.0 (+2 min)"},
                        {"type": 10, "content": table},
                        {"type": 14, "divider": True, "spacing": 1},
                        {"type": 10, "content": ledger},
                        SHEET_BUTTON,
                    ],
                }
            ]
        ]
    else:
        assert sender.messages == [
            f"**ETR Opto** · 2 moves ↗ 81.0 (+1.0)\n-# Why: Bee +1.0 (+2 min) · ETR n/a · FL n/a\n{table}\n───\n{ledger}"
        ]


def test_attributed_ledger_survives_card_rejection_with_successful_text_delivery() -> None:
    sender = RecordingSender(fail_on_calls=(1,))
    baseline: ProjectionSnapshot = {"Eff": {"points": 39.5, "minutes": 28.0}}
    current = projection_table({"Eff": (42.0, 30.0)})
    store = _notify(sender, baseline, current)

    assert sender.messages == [INCOMING_TEXT]
    assert sender.failed_components == INCOMING_CARD
    assert store.load()[ETR]["undelivered"] is False
    assert store.load()[ETR]["last_notified_projections"] == {"Eff": {"points": 42.0, "minutes": 30.0}}


def test_failed_attributed_ledger_keeps_baseline_until_successful_retry() -> None:
    sender = RecordingSender(fail_on_calls=(1, 2))
    baseline: ProjectionSnapshot = {"Eff": {"points": 39.5, "minutes": 28.0}}
    current = projection_table({"Eff": (42.0, 30.0)})
    store = _notify(sender, baseline, current)

    assert sender.failed_messages == [INCOMING_TEXT]
    assert sender.failed_components == INCOMING_CARD
    saved = store.load()[ETR]
    assert saved["undelivered"] is True
    assert saved["last_notified_projections"] == baseline
    assert saved["last_notified_lineup"] == opto(ETR, [lineup_entry(ETR, "Ace", "PG", 40.0)])

    retry = RecordingSender()
    _notify(retry, baseline, current, store=store)
    assert retry.components == INCOMING_CARD
    assert store.load()[ETR]["undelivered"] is False
    assert store.load()[ETR]["last_notified_projections"] == {"Eff": {"points": 42.0, "minutes": 30.0}}
