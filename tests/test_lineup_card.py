"""Lineup notifications as Components V2 cards, through the notifications entry point."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import lineup_notification_rendering as rendering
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


def _entry(metric: str, name: str, position: str, points: float, salary: int = 5000) -> LineupEntry:
    return lineup_entry(metric, name, position, points, salary=salary)


def _state(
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


def _notify(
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


OLD_PAIR = opto(ETR, [_entry(ETR, "Ace", "PG", 50.0), _entry(ETR, "Bee", "SG", 50.0, 5100)])
NEW_PAIR = opto(ETR, [_entry(ETR, "Ace", "PG", 50.0), _entry(ETR, "Cee", "SG", 52.0, 5100)])
PAIR_TABLE = "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 52.0\n- SG  Bee     MIN 5.1 50.0\n```"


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
                    {
                        "type": 10,
                        "content": "-# Why: Cee +4.0 (+4 min)",
                    },
                    {"type": 10, "content": PAIR_TABLE},
                    {"type": 14, "divider": True, "spacing": 1},
                    {"type": 10, "content": "```diff\n+ IN  Cee\n- OUT Bee\n```"},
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


def _text(content: str) -> dict:
    return {"type": 10, "content": content}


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


def test_rebuild_with_moved_projections_shows_the_why_line_and_no_logo_rows() -> None:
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
        _text("-# Why: E +3.5 (+2 min) · F +3.5 (+2 min)"),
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
        _text("-# Why: Cee +4.0 (+4 min)"),
        _text(
            "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Cee     MIN 5.1 50.4\n- SG  Bee     MIN 5.1 50.0\n```"
        ),
        {"type": 14, "divider": True, "spacing": 1},
        _text("```diff\n+ IN  Cee\n- OUT Bee\n```"),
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


def _tipped(entry: LineupEntry, tip: datetime | None) -> LineupEntry:
    """``entry`` with the tip-off fields the pipeline sets from the schedule."""
    if tip is None:
        return entry
    return cast(
        LineupEntry,
        {**entry, "TipoffUtc": tip.strftime("%Y-%m-%dT%H:%M:%SZ"), "TipoffSortKey": str(int(tip.timestamp()))},
    )


def _tipped_pair(ace_tip: datetime | None, cee_tip: datetime | None, cee_name: str = "Cee") -> LineupResult:
    return opto(
        ETR,
        [_tipped(_entry(ETR, "Ace", "PG", 50.0), ace_tip), _tipped(_entry(ETR, cee_name, "SG", 52.0, 5100), cee_tip)],
    )


def _lock_card_header(lock_line: str | None) -> dict:
    lines = f"## 102.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"
    return _text(lines if lock_line is None else f"{lines}\n{lock_line}")


def _send_tipped(new: LineupResult) -> RecordingSender:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: _state(OLD_PAIR, projections={})})
    _notify(sender, store, {ETR: new})
    return sender


def test_lock_line_names_every_player_of_the_next_lock() -> None:
    tip = FIXED_NOW + timedelta(minutes=23)

    sender = _send_tipped(_tipped_pair(tip, tip))

    assert sender.components[0][0]["components"][0] == _lock_card_header(
        f"-# Ace · Cee lock <t:{int(tip.timestamp())}:R>"
    )


def test_lock_line_skips_games_that_have_started() -> None:
    started, upcoming = FIXED_NOW - timedelta(minutes=30), FIXED_NOW + timedelta(hours=2)

    sender = _send_tipped(_tipped_pair(started, upcoming))

    assert sender.components[0][0]["components"][0] == _lock_card_header(
        f"-# Cee lock <t:{int(upcoming.timestamp())}:R>"
    )


def test_lock_line_is_left_out_without_tip_data() -> None:
    sender = _send_tipped(_tipped_pair(None, None))

    assert sender.components[0][0]["components"][0] == _lock_card_header(None)


def test_lock_line_is_left_out_once_every_game_has_started() -> None:
    sender = _send_tipped(_tipped_pair(FIXED_NOW - timedelta(hours=1), FIXED_NOW))

    assert sender.components[0][0]["components"][0] == _lock_card_header(None)


def test_lock_line_uses_name_shortcuts(tmp_path, monkeypatch) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text('{"Giannis Antetokounmpo": "Greek"}')
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    tip = FIXED_NOW + timedelta(minutes=5)

    sender = _send_tipped(_tipped_pair(None, tip, cee_name="Giannis Antetokounmpo"))

    assert sender.components[0][0]["components"][0] == _lock_card_header(f"-# Greek lock <t:{int(tip.timestamp())}:R>")
    assert sender.components[0][0]["components"][2] == _text(
        "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Greek   MIN 5.1 52.0\n- SG  Bee     MIN 5.1 50.0\n```"
    )
