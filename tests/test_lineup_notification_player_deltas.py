from __future__ import annotations

from tests.lineup_notification_helpers import (
    InMemoryNotificationStateStore,
    RecordingSender,
    opto_from_table,
    projection_table,
)
from tests.lineup_notification_player_deltas_helpers import ETR, SLOTS_A, SLOTS_B, TABLE_A, TABLE_B, diff_table, notify


def test_second_notification_ledger_shows_player_deltas_since_first_notification() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)
    notify(sender, store, {ETR: opto_from_table(ETR, TABLE_B, SLOTS_B)}, etr_dict=TABLE_B)

    # Gee has no baseline; every available incoming/outgoing Player delta is attributed in the ledger.
    assert len(sender.messages) == 2
    assert sender.messages[1] == (
        "**ETR Opto** · 3 swaps ↗ 96.5 (+0.5)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "  PG  Ace     MIN 5.0 31.5\n"
        "+ SG  Dee     MIN 5.0 28.0\n"
        "- SG  Bee     MIN 5.0 25.0\n"
        "+ SF  Eff     MIN 5.0 22.0\n"
        "- SF  Cee     MIN 5.0 20.0\n"
        "+ PF  Gee     MIN 5.0 15.0\n"
        "- PF  Hal     MIN 5.0 21.0\n"
        "```"
        "\n───\n```diff\n+ IN  Dee · Eff · Gee\n+     Dee +28.0 (+30 min)\n+     Eff +4.0 (+3 min)\n- OUT Bee · Cee · Hal\n-     Cee −1.0 (−1 min)\n```"
    )
    saved = store.load()[ETR]
    assert saved["last_notified_projections"] == {
        "Ace": {"points": 31.5, "minutes": 33.0},
        "Bee": {"points": 25.0, "minutes": 30.0},
        "Cee": {"points": 19.0, "minutes": 27.0},
        "Dee": {"points": 28.0, "minutes": 30.0},
        "Eff": {"points": 22.0, "minutes": 29.0},
        "Gee": {"points": 15.0, "minutes": 24.0},
        "Hal": {"points": 21.0, "minutes": 29.0},
    }


def test_ledger_attributes_all_swap_deltas_without_repeating_retained_player_deltas() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Cee": (20.0, 28.0), "Eff": (18.0, 26.0)})
    after = projection_table({"Ace": (31.2, 32.0), "Bee": (22.6, 30.0), "Cee": (20.3, 28.0), "Eff": (22.1, 30.0)})

    notify(
        sender,
        store,
        {ETR: opto_from_table(ETR, before, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Cee")])},
        etr_dict=before,
    )
    notify(
        sender, store, {ETR: opto_from_table(ETR, after, [("PG", "Ace"), ("SG", "Eff"), ("SF", "Cee")])}, etr_dict=after
    )

    # Eff entered and Bee left. Retained players' deltas are not repeated in a standalone Why.
    assert sender.messages[1] == (
        "**ETR Opto** · 1 swap ↘ 73.6 (−1.4)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "  PG  Ace     MIN 5.0 31.2\n"
        "+ SG  Eff     MIN 5.0 22.1\n"
        "- SG  Bee     MIN 5.0 25.0\n"
        "  SF  Cee     MIN 5.0 20.3\n"
        "```"
        "\n───\n```diff\n+ IN  Eff\n+     Eff +4.1 (+4 min)\n- OUT Bee\n-     Bee −2.4\n```"
    )


def test_ledger_uses_the_message_display_names_for_incoming_and_outgoing_players() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table({"Ace": (30.0, 32.0), "Jalen Williams": (25.0, 30.0), "Kenrich Williams": (18.0, 26.0)})
    after = projection_table({"Ace": (30.0, 32.0), "Jalen Williams": (23.0, 30.0), "Kenrich Williams": (20.0, 26.0)})

    notify(
        sender, store, {ETR: opto_from_table(ETR, before, [("PG", "Ace"), ("SG", "Jalen Williams")])}, etr_dict=before
    )
    notify(
        sender, store, {ETR: opto_from_table(ETR, after, [("PG", "Ace"), ("SG", "Kenrich Williams")])}, etr_dict=after
    )

    # The Williams clash is resolved once for the whole message, including the attributed details.
    assert sender.messages[1] == (
        "🚨 **ETR Opto** · 1 swap ↘ 50.0 (−5.0)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER      TM  SAL  PTS\n"
        "  PG  Ace         MIN 5.0 30.0\n"
        "+ SG  K.Williams  MIN 5.0 20.0\n"
        "- SG  J.Williams  MIN 5.0 25.0\n"
        "```"
        "\n───\n```diff\n+ IN  K.Williams\n+     K.Williams +2.0\n- OUT J.Williams\n-     J.Williams −2.0\n```"
    )


def test_unchanged_projection_shows_no_delta_and_drop_shows_negative_delta() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_c = projection_table(
        {
            "Ace": (30.0, 32.0),
            "Bee": (25.0, 30.0),
            "Cee": (19.0, 27.0),
            "Hal": (21.0, 29.0),
        }
    )

    notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    notify(sender, store, {ETR: opto_from_table(ETR, table_c, [("PG", "Hal"), ("SG", "Cee")])}, etr_dict=table_c)

    assert sender.messages[1] == (
        "🚨 **ETR Opto** · 2 swaps ↘ 40.0 (−15.0)\n"
        "-# ETR n/a · FL n/a\n"
        + diff_table(
            [
                ("+", "PG", "Hal", "21.0"),
                ("-", "PG", "Ace", "30.0"),
                ("+", "SG", "Cee", "19.0"),
                ("-", "SG", "Bee", "25.0"),
            ]
        )
        + "\n───\n```diff\n+ IN  Hal · Cee\n+     Cee −1.0 (−1 min)\n- OUT Ace · Bee\n```"
    )
