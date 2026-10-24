from __future__ import annotations

import json
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore, NotificationStateStore
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    opto_from_table,
    projection_table,
)

ETR = "ETR DK Points"


def _notify(
    sender: RecordingSender,
    store: NotificationStateStore,
    optimal_lineups: OptimalLineups,
    *,
    etr_dict: ProjectionTable | None = None,
    flabs_dict: ProjectionTable | None = None,
    combined_dict: ProjectionTable | None = None,
    send_notifications: bool = True,
    notify_lineups: dict[str, bool] | None = None,
) -> None:
    handle_notifications_and_changes(
        optimal_lineups,
        cast(WebhookSender, sender),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict=combined_dict or {},
        notify_lineups=notify_lineups if notify_lineups is not None else {ETR: True},
        send_notifications=send_notifications,
        lineup_notification_delta_threshold=0.0,
        etr_dict=etr_dict or {},
        flabs_dict=flabs_dict or {},
        combined_all_dict=combined_dict or {},
        state_store=store,
        clock=FixedClock(),
    )


TABLE_A = projection_table(
    {
        "Ace": (30.0, 32.0),
        "Bee": (25.0, 30.0),
        "Cee": (20.0, 28.0),
        "Dee": (0.0, 0.0),
        "Eff": (18.0, 26.0),
        "Hal": (21.0, 29.0),
    }
)
TABLE_B = projection_table(
    {
        "Ace": (31.5, 33.0),
        "Bee": (25.0, 30.0),
        "Cee": (19.0, 27.0),
        "Dee": (28.0, 30.0),
        "Eff": (22.0, 29.0),
        "Gee": (15.0, 24.0),
        "Hal": (21.0, 29.0),
    }
)
SLOTS_A = [("PG", "Ace"), ("SG", "Bee"), ("SF", "Cee"), ("PF", "Hal")]
SLOTS_B = [("PG", "Ace"), ("SG", "Dee"), ("SF", "Eff"), ("PF", "Gee")]


def test_second_notification_why_line_shows_player_deltas_since_first_notification() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    _notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)
    _notify(sender, store, {ETR: opto_from_table(ETR, TABLE_B, SLOTS_B)}, etr_dict=TABLE_B)

    # Gee has no baseline, so no delta. Eff's +4.0 would pass the width budget, so only Dee is shown.
    assert len(sender.messages) == 2
    assert sender.messages[1] == (
        "**ETR Opto** · 3 swaps ↗ 96.5 (+0.5)\n"
        "-# Why: Dee +28.0 (+30 min) · ETR n/a · FL n/a\n"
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
        "\n───\n```diff\n+ IN  Dee · Eff · Gee\n- OUT Bee · Cee · Hal\n```"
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


def test_why_line_shows_biggest_player_deltas_among_players_who_came_in_went_out_and_stayed() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Cee": (20.0, 28.0), "Eff": (18.0, 26.0)})
    after = projection_table({"Ace": (31.2, 32.0), "Bee": (22.6, 30.0), "Cee": (20.3, 28.0), "Eff": (22.1, 30.0)})

    _notify(
        sender,
        store,
        {ETR: opto_from_table(ETR, before, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Cee")])},
        etr_dict=before,
    )
    _notify(
        sender, store, {ETR: opto_from_table(ETR, after, [("PG", "Ace"), ("SG", "Eff"), ("SF", "Cee")])}, etr_dict=after
    )

    # Eff came in, Bee went out, Ace and Cee stayed. Biggest moves first; Ace's +1.2 would pass the width budget and Cee's +0.3 is fourth, so both are left out.
    assert sender.messages[1] == (
        "**ETR Opto** · 1 swap ↘ 73.6 (−1.4)\n"
        "-# Why: Eff +4.1 (+4 min) · Bee −2.4 · ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER  TM  SAL  PTS\n"
        "  PG  Ace     MIN 5.0 31.2\n"
        "+ SG  Eff     MIN 5.0 22.1\n"
        "- SG  Bee     MIN 5.0 25.0\n"
        "  SF  Cee     MIN 5.0 20.3\n"
        "```"
        "\n───\n```diff\n+ IN  Eff\n- OUT Bee\n```"
    )


def test_why_line_uses_the_message_display_names_and_breaks_ties_by_name() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table({"Ace": (30.0, 32.0), "Jalen Williams": (25.0, 30.0), "Kenrich Williams": (18.0, 26.0)})
    after = projection_table({"Ace": (30.0, 32.0), "Jalen Williams": (23.0, 30.0), "Kenrich Williams": (20.0, 26.0)})

    _notify(
        sender, store, {ETR: opto_from_table(ETR, before, [("PG", "Ace"), ("SG", "Jalen Williams")])}, etr_dict=before
    )
    _notify(
        sender, store, {ETR: opto_from_table(ETR, after, [("PG", "Ace"), ("SG", "Kenrich Williams")])}, etr_dict=after
    )

    # The Williams clash is resolved once for the whole message; equal moves are ordered by display name.
    assert sender.messages[1] == (
        "🚨 **ETR Opto** · 1 swap ↘ 50.0 (−5.0)\n"
        "-# Why: J.Williams −2.0 · K.Williams +2.0 · ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER      TM  SAL  PTS\n"
        "  PG  Ace         MIN 5.0 30.0\n"
        "+ SG  K.Williams  MIN 5.0 20.0\n"
        "- SG  J.Williams  MIN 5.0 25.0\n"
        "```"
        "\n───\n```diff\n+ IN  K.Williams\n- OUT J.Williams\n```"
    )


def _diff_table(rows: list[tuple[str, str, str, str]]) -> str:
    """The expected ```diff block from ``(marker, slot, name, points)`` rows.

    These fixtures use team MIN and a $5,000 salary; display names vary in length.
    """
    name_width = max(6, *(len(name) for _, _, name, _ in rows))
    lines = ["  POS PLAYER" + " " * (name_width - 6) + "  TM  SAL  PTS"]
    lines.extend(f"{marker} {pos:<3} {name:<{name_width}}  MIN 5.0 {pts:>3}" for marker, pos, name, pts in rows)
    return "```diff\n" + "\n".join(lines) + "\n```"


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

    _notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    _notify(sender, store, {ETR: opto_from_table(ETR, table_c, [("PG", "Hal"), ("SG", "Cee")])}, etr_dict=table_c)

    assert sender.messages[1] == (
        "🚨 **ETR Opto** · 2 swaps ↘ 40.0 (−15.0)\n"
        "-# Why: Cee −1.0 (−1 min) · ETR n/a · FL n/a\n"
        + _diff_table(
            [
                ("+", "PG", "Hal", "21.0"),
                ("-", "PG", "Ace", "30.0"),
                ("+", "SG", "Cee", "19.0"),
                ("-", "SG", "Bee", "25.0"),
            ]
        )
        + "\n───\n```diff\n+ IN  Hal · Cee\n- OUT Ace · Bee\n```"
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

    _notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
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
    _notify(sender, store, {ETR: new_opto}, etr_dict=TABLE_B)

    assert sender.messages == [
        "**ETR Opto** · 1 swap ↘ 53.5 (−1.5)\n"
        "-# ETR n/a · FL n/a\n"
        + _diff_table([(" ", "PG", "Ace", "31.5"), ("+", "SG", "Eff", "22.0"), ("-", "SG", "Bee", "25.0")])
        + "\n───\n```diff\n+ IN  Eff\n- OUT Bee\n```"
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
    _notify(sender, store, {ETR: opto_a}, etr_dict=TABLE_A)

    _notify(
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
        + _diff_table(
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
    _notify(sender, store, {ETR: opto_from_table(ETR, table_c, [("PG", "Ace"), ("SG", "Eff")])}, etr_dict=table_c)

    # Player deltas, total change and added/removed are all measured against run 1, the last
    # notification, not the unsent run 2 (Ace + Dee, Eff at 22.0 / 29 min).
    assert sender.messages[1:] == [
        "🚨 **ETR Opto** · 1 swap ↘ 55.5 (−40.5)\n"
        "-# Why: Eff +6.0 (+4 min) · ETR n/a · FL n/a\n"
        + _diff_table(
            [
                (" ", "PG", "Ace", "31.5"),
                ("+", "SG", "Eff", "24.0"),
                ("-", "SG", "Bee", "25.0"),
                ("-", "SF", "Cee", "20.0"),
                ("-", "PF", "Hal", "21.0"),
            ]
        )
        + "\n───\n```diff\n+ IN  Eff\n- OUT Bee · Cee · Hal\n```"
    ]


def test_minutes_only_change_is_not_a_projection_move() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_b = projection_table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Hal": (21.0, 33.5)})

    _notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    _notify(sender, store, {ETR: opto_from_table(ETR, table_b, [("PG", "Ace"), ("SG", "Hal")])}, etr_dict=table_b)

    assert sender.messages[1] == (
        "**ETR Opto** · 1 swap ↘ 51.0 (−4.0)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a\n"
        + _diff_table([(" ", "PG", "Ace", "30.0"), ("+", "SG", "Hal", "21.0"), ("-", "SG", "Bee", "25.0")])
        + "\n───\n```diff\n+ IN  Hal\n- OUT Bee\n```"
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
    # The ETR table disagrees on purpose: only the Metric's own table may feed its Player deltas.
    etr_noise = projection_table({"Eff": (99.0, 40.0)})

    _notify(
        sender,
        store,
        {metric: opto_from_table(metric, table_a, [("PG", "Ace"), ("SG", "Bee")], projection_field)},
        etr_dict=etr_noise,
        notify_lineups=notify_lineups,
        flabs_dict=table_a if table_kwarg == "flabs_dict" else None,
        combined_dict=table_a if table_kwarg == "combined_dict" else None,
    )
    _notify(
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
        "-# Why: Eff +2.5 · Ace +1.0 · ETR n/a · FL n/a\n"
        + _diff_table([(" ", "PG", "Ace", "31.0"), ("+", "SG", "Eff", "20.5"), ("-", "SG", "Bee", "25.0")])
        + "\n───\n```diff\n+ IN  Eff\n- OUT Bee\n```"
    )


GARLAND_BEFORE = {
    "Jalen Brunson": (48.0, 36.0),
    "Anthony Edwards": (47.0, 37.0),
    "Darius Garland": (37.4, 30.0),
    "Kevin Ellis": (30.0, 27.5),
}
GARLAND_AFTER = {
    "Jalen Brunson": (48.0, 36.0),
    "Anthony Edwards": (47.0, 37.0),
    "Darius Garland": (40.2, 33.0),
    "Kevin Ellis": (30.0, 26.0),
}


def test_why_line_leaves_out_players_whose_points_did_not_move() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = projection_table(GARLAND_BEFORE)
    after = projection_table(GARLAND_AFTER)

    _notify(
        sender,
        store,
        {ETR: opto_from_table(ETR, before, [("PG", "Jalen Brunson"), ("SG", "Anthony Edwards")])},
        etr_dict=before,
    )
    _notify(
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

    # Garland has a points and a minutes delta. Ellis has a minutes-only delta and Brunson and Edwards
    # did not move, so none of them is in the Why line.
    assert sender.messages[1] == (
        "🚨 **ETR Opto** · 2 swaps ↗ 165.2 (+70.2)\n"
        "-# Why: Garland +2.8 (+3 min) · ETR n/a · FL n/a\n"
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

    _notify(
        sender,
        store,
        {ETR: opto_from_table(ETR, before, [("PG", "Jalen Brunson"), ("SG", "Kevin Ellis")])},
        etr_dict=before,
    )
    _notify(
        sender,
        store,
        {ETR: opto_from_table(ETR, after, [("PG", "Jalen Brunson"), ("SG", "Darius Garland")])},
        etr_dict=after,
    )

    assert (
        sender.messages[1]
        .split("\n───", 1)[0]
        .endswith(
            "```diff\n"
            "  POS PLAYER   TM  SAL  PTS\n"
            "  PG  Brunson  MIN 5.0 48.0\n"
            "+ SG  Garland  MIN 5.0 40.2\n"
            "- SG  Ellis    MIN 5.0 30.0\n"
            "```"
        )
    )


def test_why_line_says_re_optimized_when_no_player_projection_moved() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    _notify(sender, store, {ETR: opto_from_table(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)
    # No projection moved, so the Opto changed only because it was re-optimized.
    _notify(
        sender,
        store,
        {ETR: opto_from_table(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Eff"), ("PF", "Hal")])},
        etr_dict=TABLE_A,
    )

    assert sender.messages[1] == (
        "**ETR Opto** · 1 swap ↘ 94.0 (−2.0)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a\n"
        + _diff_table(
            [
                (" ", "PG", "Ace", "30.0"),
                (" ", "SG", "Bee", "25.0"),
                ("+", "SF", "Eff", "18.0"),
                ("-", "SF", "Cee", "20.0"),
                (" ", "PF", "Hal", "21.0"),
            ]
        )
        + "\n───\n```diff\n+ IN  Eff\n- OUT Cee\n```"
    )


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

    _notify(sender, store, {ETR: new_opto}, etr_dict=TABLE_B)

    # The total change and the diff rows are against the previous run's Opto, not an empty baseline.
    # There is no snapshot to measure Player deltas against, so the Why line has no deltas.
    assert sender.messages == [
        "🚨 **ETR Opto** · 1 swap ↗ 103.5 (+7.5)\n"
        "-# ETR n/a · FL n/a\n"
        + _diff_table(
            [
                (" ", "PG", "Ace", "31.5"),
                (" ", "SG", "Bee", "25.0"),
                (" ", "SF", "Cee", "19.0"),
                ("+", "PF", "Dee", "28.0"),
                ("-", "PF", "Hal", "21.0"),
            ]
        )
        + "\n───\n```diff\n+ IN  Dee\n- OUT Hal\n```"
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

    _notify(sender, store, {ETR: opto}, etr_dict=TABLE_A)

    assert sender.messages == [
        "**ETR Opto** ↗ 96.0 (+0.0)\n"
        "-# ETR n/a · FL n/a\n"
        + _diff_table(
            [
                (" ", "PG", "Ace", "30.0"),
                (" ", "SG", "Bee", "25.0"),
                (" ", "SF", "Cee", "20.0"),
                (" ", "PF", "Hal", "21.0"),
            ]
        )
    ]
