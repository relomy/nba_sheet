from __future__ import annotations

import json

import pytest

from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore
from tests.lineup_notification_helpers import (
    InMemoryNotificationStateStore,
    RecordingSender,
    opto_from_table,
    projection_table,
)
from tests.lineup_notification_player_deltas_helpers import (
    ETR,
    SLOTS_A,
    TABLE_A,
    TABLE_B,
    diff_table,
    notify,
    notify_etr,
)


def test_old_state_without_snapshot_loads_without_resending_then_first_message_has_no_deltas(tmp_path) -> None:
    sender = RecordingSender()
    state_file = tmp_path / "optimized_lineups.json"
    store = JsonFileNotificationStateStore(state_file)
    old_opto = opto_from_table(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])
    # State written before Player deltas existed has no "last_notified_projections".
    state_file.write_text(
        json.dumps(
            {
                ETR: {
                    "current_lineup": old_opto,
                    "last_notified_lineup": old_opto,
                    "pending_bootstrap_notification": False,
                }
            }
        ),
        encoding="utf-8",
    )

    notify_etr(sender, store, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])
    assert sender.messages == []
    assert store.load() == {
        ETR: {
            "current_lineup": old_opto,
            "last_notified_lineup": old_opto,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
            "undelivered": False,
            "undelivered_debug_note": None,
        }
    }

    new_opto = opto_from_table(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Eff")])
    notify(sender, store, {ETR: new_opto}, etr_dict=TABLE_B)

    assert sender.messages == [
        (
            "**ETR Opto** · 1 swap ↘ 53.5 (−1.5)\n"
            "-# ETR n/a · FL n/a\n"
            "```diff\n"
            "  POS PLAYER  TM  SAL  PTS\n"
            "  PG  Ace     MIN 5.0 31.5\n"
            "+ SG  Eff     MIN 5.0 22.0\n"
            "\n"
            "- SG  Bee     MIN 5.0 25.0\n"
            "```"
            "\n───\n```diff\n+ IN  Eff\n- OUT Bee\n```"
        )
    ]
    assert store.load() == {
        ETR: {
            "current_lineup": new_opto,
            "last_notified_lineup": new_opto,
            "last_notified_projections": {
                "Ace": {"points": 31.5, "minutes": 33.0},
                "Bee": {"points": 25.0, "minutes": 30.0},
                "Cee": {"points": 19.0, "minutes": 27.0},
                "Dee": {"points": 28.0, "minutes": 30.0},
                "Eff": {"points": 22.0, "minutes": 29.0},
                "Gee": {"points": 15.0, "minutes": 24.0},
                "Hal": {"points": 21.0, "minutes": 29.0},
            },
            "pending_bootstrap_notification": False,
            "undelivered": False,
            "undelivered_debug_note": None,
        }
    }


@pytest.mark.parametrize(
    ("send_notifications", "notify_lineups"),
    [
        pytest.param(False, {ETR: True}, id="dry_run"),
        pytest.param(True, {ETR: False}, id="muted_metric"),
    ],
)
def test_unsent_run_keeps_baseline_so_next_message_measures_since_last_notification(
    send_notifications: bool, notify_lineups: dict[str, bool]
) -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    opto_a = opto_from_table(ETR, TABLE_A, SLOTS_A)
    opto_b = opto_from_table(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Dee")])
    notify(sender, store, {ETR: opto_a}, etr_dict=TABLE_A)

    notify(
        sender,
        store,
        {ETR: opto_b},
        etr_dict=TABLE_B,
        send_notifications=send_notifications,
        notify_lineups=notify_lineups,
    )
    # Only run 1 sent. Run 2 moved the current Opto forward but kept run 1's Opto and snapshot.
    assert sender.messages == [
        "**ETR Opto** 96.0\n"
        "-# ETR n/a · FL n/a\n"
        + diff_table(
            [
                ("+", "PG", "Ace", "30.0"),
                ("+", "SG", "Bee", "25.0"),
                ("+", "SF", "Cee", "20.0"),
                ("+", "PF", "Hal", "21.0"),
            ]
        )
    ]
    assert store.load() == {
        ETR: {
            "current_lineup": opto_b,
            "last_notified_lineup": opto_a,
            "last_notified_projections": {
                "Ace": {"points": 30.0, "minutes": 32.0},
                "Bee": {"points": 25.0, "minutes": 30.0},
                "Cee": {"points": 20.0, "minutes": 28.0},
                "Dee": {"points": 0.0, "minutes": 0.0},
                "Eff": {"points": 18.0, "minutes": 26.0},
                "Hal": {"points": 21.0, "minutes": 29.0},
            },
            "pending_bootstrap_notification": False,
            "undelivered": False,
            "undelivered_debug_note": None,
        }
    }

    table_c = projection_table({"Ace": (31.5, 33.0), "Dee": (28.0, 30.0), "Eff": (24.0, 30.0)})
    notify_etr(sender, store, table_c, [("PG", "Ace"), ("SG", "Eff")])

    # Total change and added/removed are all measured against run 1, the last
    # notification, not the unsent run 2 (Ace + Dee, Eff at 22.0 / 29 min).
    assert sender.messages[1:] == [
        (
            "🚨 **ETR Opto** · 1 swap ↘ 55.5 (−40.5)\n"
            "-# ETR n/a · FL n/a\n"
            "```diff\n"
            "  POS PLAYER  TM  SAL  PTS\n"
            "  PG  Ace     MIN 5.0 31.5\n"
            "+ SG  Eff     MIN 5.0 24.0\n"
            "\n"
            "- SG  Bee     MIN 5.0 25.0\n"
            "- SF  Cee     MIN 5.0 20.0\n"
            "- PF  Hal     MIN 5.0 21.0\n"
            "```"
            "\n───\n```diff\n+ IN  Eff\n- OUT Bee · Cee · Hal\n```"
        )
    ]


def test_bootstrap_compares_against_previous_run_opto_with_no_player_deltas() -> None:
    sender = RecordingSender()
    new_opto = opto_from_table(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Cee"), ("PF", "Dee")])
    store = InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": opto_from_table(ETR, TABLE_A, SLOTS_A),
                "last_notified_lineup": None,
                "last_notified_projections": None,
                "pending_bootstrap_notification": False,
                "undelivered": False,
                "undelivered_debug_note": None,
            }
        }
    )

    notify(sender, store, {ETR: new_opto}, etr_dict=TABLE_B)

    # The total change and the diff rows are against the previous run's Opto, not an empty baseline.
    # The ledger has no Player delta lines; the swap is named and the total change is against the previous Opto.
    assert sender.messages == [
        (
            "🚨 **ETR Opto** · 1 swap ↗ 103.5 (+7.5)\n"
            "-# ETR n/a · FL n/a\n"
            "```diff\n"
            "  POS PLAYER  TM  SAL  PTS\n"
            "  PG  Ace     MIN 5.0 31.5\n"
            "  SG  Bee     MIN 5.0 25.0\n"
            "  SF  Cee     MIN 5.0 19.0\n"
            "+ PF  Dee     MIN 5.0 28.0\n"
            "\n"
            "- PF  Hal     MIN 5.0 21.0\n"
            "```"
            "\n───\n```diff\n+ IN  Dee\n- OUT Hal\n```"
        )
    ]
    saved = store.load()[ETR]
    assert saved["last_notified_lineup"] == new_opto


def test_pending_bootstrap_with_unchanged_players_reports_zero_total_change() -> None:
    sender = RecordingSender()
    opto = opto_from_table(ETR, TABLE_A, SLOTS_A)
    store = InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": opto,
                "last_notified_lineup": None,
                "last_notified_projections": None,
                "pending_bootstrap_notification": True,
                "undelivered": False,
                "undelivered_debug_note": None,
            }
        }
    )

    notify(sender, store, {ETR: opto}, etr_dict=TABLE_A)

    assert sender.messages == [
        "**ETR Opto** ↗ 96.0 (+0.0)\n"
        "-# ETR n/a · FL n/a\n"
        + diff_table(
            [
                (" ", "PG", "Ace", "30.0"),
                (" ", "SG", "Bee", "25.0"),
                (" ", "SF", "Cee", "20.0"),
                (" ", "PF", "Hal", "21.0"),
            ]
        )
    ]
