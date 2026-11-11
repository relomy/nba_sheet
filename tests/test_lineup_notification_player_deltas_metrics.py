from __future__ import annotations

import pytest

from tests.lineup_notification_helpers import (
    InMemoryNotificationStateStore,
    RecordingSender,
    opto_from_table,
    projection_table,
)
from tests.lineup_notification_player_deltas_helpers import (
    ETR,
    GARLAND_AFTER,
    GARLAND_BEFORE,
    SLOTS_A,
    TABLE_A,
    notify,
    notify_etr,
)


def test_minutes_only_change_is_not_a_projection_move() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_b = projection_table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Hal": (21.0, 33.5)})

    notify_etr(sender, store, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])
    notify_etr(sender, store, table_b, [("PG", "Ace"), ("SG", "Hal")])

    assert sender.messages[1] == (
        "**ETR Opto** · 1 swap ↘ 51.0 (−4.0)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "  PG  Ace     MIN 5.0 30.0\n"
        "+ SG  Hal     MIN 5.0 21.0\n"
        "\n"
        "- SG  Bee     MIN 5.0 25.0\n"
        "```"
        "\n───\n```diff\n+ IN  Hal\n- OUT Bee\n```"
    )


@pytest.mark.parametrize(
    ("metric", "display_name", "table_kwarg", "projection_field"),
    [
        pytest.param("FL DK Points", "FL", "flabs_dict", "DK Points", id="fl"),
        pytest.param("Averaged DK Points", "ETR/FL Averaged", "combined_dict", "Avg DK Points", id="averaged"),
    ],
)
def test_each_metric_measures_player_deltas_on_its_own_projection_table(
    metric: str, display_name: str, table_kwarg: str, projection_field: str
) -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_a = projection_table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Eff": (18.0, 26.0)}, projection_field)
    table_b = projection_table({"Ace": (31.0, 32.0), "Bee": (25.0, 30.0), "Eff": (20.5, 26.0)}, projection_field)
    notify_lineups = {metric: True}
    # The ETR table disagrees on purpose: only the Metric's own table may feed its diff rows.
    etr_noise = projection_table({"Eff": (99.0, 40.0)})

    notify(
        sender,
        store,
        {metric: opto_from_table(metric, table_a, [("PG", "Ace"), ("SG", "Bee")], projection_field)},
        etr_dict=etr_noise,
        notify_lineups=notify_lineups,
        flabs_dict=table_a if table_kwarg == "flabs_dict" else None,
        combined_dict=table_a if table_kwarg == "combined_dict" else None,
    )
    notify(
        sender,
        store,
        {metric: opto_from_table(metric, table_b, [("PG", "Ace"), ("SG", "Eff")], projection_field)},
        etr_dict=etr_noise,
        notify_lineups=notify_lineups,
        flabs_dict=table_b if table_kwarg == "flabs_dict" else None,
        combined_dict=table_b if table_kwarg == "combined_dict" else None,
    )

    assert sender.messages[1] == (
        f"**{display_name} Opto** · 1 swap ↘ 51.5 (−3.5)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "  PG  Ace     MIN 5.0 31.0\n"
        "+ SG  Eff     MIN 5.0 20.5\n"
        "\n"
        "- SG  Bee     MIN 5.0 25.0\n"
        "```"
        "\n───\n```diff\n+ IN  Eff\n- OUT Bee\n```"
    )


def test_ledger_names_swaps_without_player_deltas_or_unchanged_players() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table(GARLAND_BEFORE)
    after = projection_table(GARLAND_AFTER)

    notify_etr(sender, store, before, [("PG", "Jalen Brunson"), ("SG", "Anthony Edwards")])
    notify(
        sender,
        store,
        {
            ETR: opto_from_table(
                ETR,
                after,
                [("PG", "Jalen Brunson"), ("SG", "Anthony Edwards"), ("SF", "Darius Garland"), ("PF", "Kevin Ellis")],
            )
        },
        etr_dict=after,
    )

    # Garland has points/minutes changes and Ellis has only minutes changes. The ledger lists only the
    # swapped-in players: no Player delta lines, and neither unchanged player gets a detail row.
    assert sender.messages[1] == (
        "🚨 **ETR Opto** · 2 swaps ↗ 165.2 (+70.2)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER   TM  SAL  PTS\n"
        "  PG  Brunson  MIN 5.0 48.0\n"
        "  SG  Edwards  MIN 5.0 47.0\n"
        "+ SF  Garland  MIN 5.0 40.2\n"
        "+ PF  Ellis    MIN 5.0 30.0\n"
        "```"
        "\n───\n```diff\n+ IN  Garland · Ellis\n```"
    )


def test_diff_rows_stay_in_pre_delta_form_when_deltas_exist() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table(GARLAND_BEFORE)
    after = projection_table(GARLAND_AFTER)

    notify_etr(sender, store, before, [("PG", "Jalen Brunson"), ("SG", "Kevin Ellis")])
    notify_etr(sender, store, after, [("PG", "Jalen Brunson"), ("SG", "Darius Garland")])

    assert (
        sender.messages[1]
        .split("\n───", 1)[0]
        .endswith(
            "```diff\n"
            "  POS PLAYER   TM  SAL  PTS\n"
            "  PG  Brunson  MIN 5.0 48.0\n"
            "+ SG  Garland  MIN 5.0 40.2\n"
            "\n"
            "- SG  Ellis    MIN 5.0 30.0\n"
            "```"
        )
    )


def test_why_line_says_re_optimized_when_no_player_projection_moved() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    notify_etr(sender, store, TABLE_A, SLOTS_A)
    # No projection moved, so the Opto changed only because it was re-optimized.
    notify_etr(sender, store, TABLE_A, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Eff"), ("PF", "Hal")])

    assert sender.messages[1] == (
        "**ETR Opto** · 1 swap ↘ 94.0 (−2.0)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "  PG  Ace     MIN 5.0 30.0\n"
        "  SG  Bee     MIN 5.0 25.0\n"
        "+ SF  Eff     MIN 5.0 18.0\n"
        "  PF  Hal     MIN 5.0 21.0\n"
        "\n"
        "- SF  Cee     MIN 5.0 20.0\n"
        "```"
        "\n───\n```diff\n+ IN  Eff\n- OUT Cee\n```"
    )
