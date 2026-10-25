"""Lineup notifications as Components V2 cards, through the notifications entry point."""

from __future__ import annotations

import logging

import pytest

from tests.lineup_card_helpers import (
    AVERAGED,
    ETR,
    ETR_TS,
    FL_TS,
    GREEN,
    GREY,
    NEW_PAIR,
    OLD_PAIR,
    PAIR_TABLE,
    RED,
    SHEET_BUTTON,
    _entry,
    _notify,
    _state,
    _temp_topn_state_file,  # noqa: F401
    _text,
)
from tests.lineup_notification_helpers import InMemoryNotificationStateStore, RecordingSender, opto


def test_one_player_swap_is_sent_as_a_green_card() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore(
        {ETR: _state(OLD_PAIR, projections={"Cee": {"points": 48.0, "minutes": 28}})}
    )

    _notify(sender, store, {ETR: NEW_PAIR}, etr_points={"Ace": (50.0, 30.0), "Cee": (52.0, 32.0)})

    assert sender.messages == []
    assert sender.components == [
        [
            {
                "type": 17,
                "accent_color": GREEN,
                "components": [
                    {
                        "type": 10,
                        "content": f"## 102.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>",
                    },
                    {"type": 10, "content": PAIR_TABLE},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": "```diff\n+ IN  Cee\n+     Cee +4.0 (+4 min)\n- OUT Bee\n```"},
                    SHEET_BUTTON,
                ],
            }
        ]
    ]


def test_card_without_a_spreadsheet_id_has_no_sheet_button() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})

    _notify(sender, store, {ETR: NEW_PAIR}, spreadsheet_id="")

    assert sender.components == [
        [
            {
                "type": 17,
                "accent_color": GREEN,
                "components": [
                    {"type": 10, "content": f"## 102.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"},
                    {"type": 10, "content": "-# Why: re-optimized (no projection moves among swaps)"},
                    {"type": 10, "content": PAIR_TABLE},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": "```diff\n+ IN  Cee\n- OUT Bee\n```"},
                ],
            }
        ]
    ]


def _card(accent: int, *components: dict) -> list[list[dict]]:
    """What the sender records for one card sent: a payload holding one container."""
    return [[{"type": 17, "accent_color": accent, "components": [*components, SHEET_BUTTON]}]]


def test_multi_swap_drop_with_moves_is_a_red_card() -> None:
    old = opto(
        ETR,
        [
            _entry(ETR, "Ace", "PG", 40.0),
            _entry(ETR, "Bee", "SG", 40.0),
            _entry(ETR, "Cee", "SF", 40.0),
            _entry(ETR, "Dee", "PF", 40.0),
        ],
    )
    new = opto(
        ETR,
        [
            _entry(ETR, "Bee", "PG", 40.0),
            _entry(ETR, "Eff", "SG", 38.0),
            _entry(ETR, "Gee", "SF", 38.3),
            _entry(ETR, "Dee", "C", 40.0),
        ],
    )
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(old, projections={})})

    _notify(sender, store, {ETR: new})

    assert sender.components == _card(
        RED,
        _text(f"## 156.3 ▼ −3.7\n**ETR Opto** · 2 swaps · 2 moves\n-# data updated <t:{ETR_TS}:R>"),
        _text("-# Why: re-optimized (no projection moves among swaps)"),
        _text(
            "```diff\n"
            "  POS PLAYER  TM  SAL  PTS\n"
            "  PG  Bee     MIN 5.0 40.0 ↻SG\n"
            "- PG  Ace     MIN 5.0 40.0\n"
            "+ SG  Eff     MIN 5.0 38.0\n"
            "+ SF  Gee     MIN 5.0 38.3\n"
            "- SF  Cee     MIN 5.0 40.0\n"
            "  C   Dee     MIN 5.0 40.0 ↻PF\n"
            "```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  Eff · Gee\n- OUT Ace · Cee\n\n↻ MOVE Bee SG → PG\n       Dee PF → C\n```"),
    )


def test_rebuild_card_has_the_alert() -> None:
    old = opto(ETR, [_entry(ETR, name, pos, 30.0) for name, pos in zip("ABCD", ["PG", "SG", "SF", "PF"], strict=True)])
    new = opto(ETR, [_entry(ETR, name, pos, 30.5) for name, pos in zip("EFGH", ["PG", "SG", "SF", "PF"], strict=True)])
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(old, projections={})})

    _notify(sender, store, {ETR: new})

    assert sender.components == _card(
        GREEN,
        _text(f"## 🚨 122.0 ▲ +2.0\n**ETR Opto** · 4 swaps\n-# data updated <t:{ETR_TS}:R>"),
        _text("-# Why: re-optimized (no projection moves among swaps)"),
        _text(
            "```diff\n"
            "  POS PLAYER  TM  SAL  PTS\n"
            "+ PG  E       MIN 5.0 30.5\n"
            "+ SG  F       MIN 5.0 30.5\n"
            "+ SF  G       MIN 5.0 30.5\n"
            "+ PF  H       MIN 5.0 30.5\n"
            "- out A·B·C·D\n"
            "```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  E · F · G · H\n- OUT A · B · C · D\n```"),
    )


def test_rebuild_with_moved_projections_keeps_all_details_inside_the_ledger() -> None:
    old = opto(ETR, [_entry(ETR, name, pos, 30.0) for name, pos in zip("ABCD", ["PG", "SG", "SF", "PF"], strict=True)])
    new = opto(ETR, [_entry(ETR, name, pos, 30.5) for name, pos in zip("EFGH", ["PG", "SG", "SF", "PF"], strict=True)])
    sender = RecordingSender()
    store = InMemoryNotificationStateStore(
        {ETR: _state(old, projections={name: {"points": 27.0, "minutes": 28} for name in "EFGH"})}
    )

    _notify(sender, store, {ETR: new}, etr_points={name: (30.5, 30.0) for name in "EFGH"})

    assert sender.components == _card(
        GREEN,
        _text(f"## 🚨 122.0 ▲ +2.0\n**ETR Opto** · 4 swaps\n-# data updated <t:{ETR_TS}:R>"),
        _text(
            "```diff\n"
            "  POS PLAYER  TM  SAL  PTS\n"
            "+ PG  E       MIN 5.0 30.5\n"
            "+ SG  F       MIN 5.0 30.5\n"
            "+ SF  G       MIN 5.0 30.5\n"
            "+ PF  H       MIN 5.0 30.5\n"
            "- out A·B·C·D\n"
            "```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text(
            "```diff\n+ IN  E · F · G · H\n+     E +3.5 (+2 min)\n+     F +3.5 (+2 min)\n+     G +3.5 (+2 min)\n+     H +3.5 (+2 min)\n- OUT A · B · C · D\n```"
        ),
    )


def test_zero_change_total_is_a_grey_card() -> None:
    # An undelivered notification is re-sent whatever the threshold says, so a zero change can send.
    new = opto(ETR, [_entry(ETR, "Ace", "PG", 50.0), _entry(ETR, "Cee", "SG", 50.0, 5100)])
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={}, undelivered=True)})

    _notify(sender, store, {ETR: new})

    assert sender.components == _card(
        GREY,
        _text(f"## 100.0 +0.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"),
        _text("-# Why: re-optimized (no projection moves among swaps)"),
        _text(
            "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 50.0\n- SG  Bee     MIN 5.1 50.0\n```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  Cee\n- OUT Bee\n```"),
    )


def test_no_baseline_is_a_grey_card_without_a_why_line() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    _notify(sender, store, {ETR: OLD_PAIR})

    assert sender.components == _card(
        GREY,
        _text(f"## 100.0\n**ETR Opto**\n-# data updated <t:{ETR_TS}:R>"),
        _text("```diff\n  POS PLAYER  TM  SAL  PTS\n+ PG  Ace     MIN 5.0 50.0\n+ SG  Bee     MIN 5.1 50.0\n```"),
    )


def test_same_as_etr_card_shows_both_data_ages_and_the_note() -> None:
    etr_new = opto(ETR, [_entry(ETR, "Ace", "PG", 50.0), _entry(ETR, "Cee", "SG", 52.0, 5100)])
    avg_old = opto(AVERAGED, [_entry(AVERAGED, "Ace", "PG", 50.0), _entry(AVERAGED, "Bee", "SG", 50.0, 5100)])
    avg_new = opto(AVERAGED, [_entry(AVERAGED, "Ace", "PG", 50.0), _entry(AVERAGED, "Cee", "SG", 51.0, 5100)])
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(etr_new), AVERAGED: _state(avg_old, projections={})})

    _notify(sender, store, {ETR: etr_new, AVERAGED: avg_new})

    assert sender.components == _card(
        GREEN,
        _text(
            f"## 101.0 ▲ +1.0\n**ETR/FL Averaged Opto** · 1 swap\n-# data updated ETR <t:{ETR_TS}:R> · FL <t:{FL_TS}:R>"
        ),
        _text("-# Why: re-optimized (no projection moves among swaps)"),
        _text("Note: ETR/FL averaged lineup is the same as ETR (players + salary)."),
    )


def test_debug_send_has_the_debug_note_at_the_top() -> None:
    new = opto(ETR, [_entry(ETR, "Ace", "PG", 50.0), _entry(ETR, "Cee", "SG", 50.4, 5100)])
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})

    _notify(sender, store, {ETR: new}, threshold=0.5)

    assert sender.components == _card(
        GREEN,
        _text(
            "-# DEBUG: Sent despite delta threshold (|delta|=0.40 <= threshold=0.50); "
            "this would normally be suppressed.\n"
            f"## 100.4 ▲ +0.4\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"
        ),
        _text("-# Why: re-optimized (no projection moves among swaps)"),
        _text(
            "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 50.4\n- SG  Bee     MIN 5.1 50.0\n```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  Cee\n- OUT Bee\n```"),
    )


def test_failed_debug_send_is_re_sent_next_run_as_the_same_debug_card() -> None:
    new = opto(ETR, [_entry(ETR, "Ace", "PG", 50.0), _entry(ETR, "Cee", "SG", 50.4, 5100)])
    store = InMemoryNotificationStateStore(
        {ETR: _state(OLD_PAIR, projections={"Cee": {"points": 48.0, "minutes": 28}})}
    )
    points = {"Ace": (50.0, 30.0), "Cee": (52.0, 32.0)}
    debug_card = _card(
        GREEN,
        _text(
            "-# DEBUG: Sent despite delta threshold (|delta|=0.40 <= threshold=0.50); "
            "this would normally be suppressed.\n"
            f"## 100.4 ▲ +0.4\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"
        ),
        _text(
            "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 50.4\n- SG  Bee     MIN 5.1 50.0\n```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  Cee\n+     Cee +4.0 (+4 min)\n- OUT Bee\n```"),
    )
    failing = RecordingSender(fail_on_calls=(1, 2))
    _notify(failing, store, {ETR: new}, etr_points=points, threshold=0.5)
    assert failing.failed_components == debug_card

    sender = RecordingSender()
    _notify(sender, store, {ETR: new}, etr_points=points, threshold=0.5)

    assert sender.components == debug_card
    assert store.load()[ETR]["undelivered"] is False


ONE_SWAP_TEXT = (
    "**ETR Opto** · 1 swap ↗ 102.0 (+2.0)\n"
    "-# Why: re-optimized (no projection moves among swaps) · ETR 1m · FL 2h\n"
    f"{PAIR_TABLE}\n───\n```diff\n+ IN  Cee\n- OUT Bee\n```"
)


def test_failed_card_is_re_sent_as_the_stage_1_text(caplog: pytest.LogCaptureFixture) -> None:
    sender = RecordingSender(fail_on_calls=(1,))
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})

    caplog.set_level(logging.WARNING)
    _notify(sender, store, {ETR: NEW_PAIR})

    assert len(sender.failed_components) == 1
    assert sender.messages == [ONE_SWAP_TEXT]
    assert [r.getMessage() for r in caplog.records if "Components V2" in r.getMessage()] == [
        "Components V2 send failed; falling back to text. notification=ETR DK Points error=send 1 failed"
    ]
    assert store.load()[ETR]["last_notified_lineup"] == NEW_PAIR


def test_switch_off_sends_only_the_stage_1_text() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})

    _notify(sender, store, {ETR: NEW_PAIR}, discord_components_v2=False)

    assert sender.components == []
    assert sender.failed_components == []
    assert sender.messages == [ONE_SWAP_TEXT]


def test_required_and_ignored_players_and_the_conflict_note_follow_the_diff_table() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})

    _notify(sender, store, {ETR: NEW_PAIR}, required_players=["Ace", "Bee"], ignored_players=["Bee", "Zed"])

    assert sender.components == _card(
        GREEN,
        _text(f"## 102.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"),
        _text("-# Why: re-optimized (no projection moves among swaps)"),
        _text(PAIR_TABLE),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  Cee\n- OUT Bee\n```"),
        _text(
            "Note: ignored overrides required for Bee.\n"
            "Required players:\n```text\nAce  MIN\n```\n"
            "Ignored players:\n```text\nBee\nZed\n```"
        ),
    )


def test_card_and_text_both_failing_leave_the_notification_undelivered(caplog: pytest.LogCaptureFixture) -> None:
    sender = RecordingSender(fail_on_calls=(1, 2))
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})

    caplog.set_level(logging.WARNING)
    _notify(sender, store, {ETR: NEW_PAIR})

    assert sender.failed_messages == [ONE_SWAP_TEXT]
    assert [r.getMessage() for r in caplog.records if "NOTIFICATION_FAILURE" in r.getMessage()] == [
        "NOTIFICATION_FAILURE notification=ETR DK Points error=send 2 failed"
    ]
    saved = store.load()[ETR]
    assert saved["last_notified_lineup"] == OLD_PAIR
    assert saved["undelivered"] is True
