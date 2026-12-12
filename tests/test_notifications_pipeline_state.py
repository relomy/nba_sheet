"""Notifications pipeline state tests: metric send, bootstrap, and delta threshold."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import cast

import pytest

from nba_sheet.services.types import LineupResult
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    InMemoryNotificationStateStore,
    RecordingSender,
)
from tests.notifications_pipeline_state_helpers import (
    AVERAGED_METRIC,
    AVERAGED_OLD,
    AVERAGED_SWAP_MESSAGE,
    FL_METRIC,
    METRIC,
    OLD,
    lineup,
    metric_state,
    run_pipeline,
    swap_message,
)


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param([("A", 50.2), ("B", 49.9)], id="under_threshold"),
        pytest.param([("A", 50.6), ("B", 50.0)], id="over_threshold"),
    ],
)
def test_same_players_updates_current_without_notify(entries: list[tuple[str, float]]) -> None:
    new = lineup(METRIC, entries)
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert bot.messages == []
    assert store.load() == {METRIC: metric_state(new, OLD)}


def test_first_run_bootstraps_regardless_of_threshold() -> None:
    store = InMemoryNotificationStateStore()

    bot = RecordingSender()
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: OLD},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=500.0,
    )

    assert bot.messages == [
        (
            "**ETR Opto** 100.0\n-# ETR n/a · FL n/a\n```diff\n"
            "  POS PLAYER  TM SAL  PTS\n"
            "+ PG  A       T  5.0 50.0\n"
            "+ SG  B       T  5.1 50.0\n```"
        ),
    ]
    assert store.load() == {METRIC: metric_state(OLD, OLD, projections={})}


@pytest.mark.parametrize(
    ("new_points", "delta_text"),
    [
        pytest.param(50.4, "0.40", id="under_threshold"),
        pytest.param(50.5, "0.50", id="at_threshold"),
    ],
)
def test_changed_players_at_or_under_threshold_sends_debug_notification_and_advances_baseline(
    new_points: float, delta_text: str
) -> None:
    new = lineup(METRIC, [("A", 50.0), ("C", new_points)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert bot.messages == [
        f"DEBUG: Sent despite delta threshold (|delta|={delta_text} <= threshold=0.50); "
        "this would normally be suppressed.\n\n" + swap_message(new_points)
    ]
    assert store.load() == {METRIC: metric_state(new, new, projections={})}


@pytest.mark.parametrize(
    "new_points",
    [
        pytest.param(50.0, id="exact_zero"),
        pytest.param(50.000000000001, id="tiny_noise"),
    ],
)
def test_changed_players_with_zero_total_change_stays_suppressed(new_points: float) -> None:
    new = lineup(METRIC, [("A", 50.0), ("C", new_points)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert bot.messages == []
    assert store.load() == {METRIC: metric_state(new, OLD)}


def test_changed_players_over_threshold_notifies_and_advances_baseline() -> None:
    new = lineup(METRIC, [("A", 50.0), ("C", 50.7)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert bot.messages == [
        (
            "**ETR Opto** · 1 swap ↗ 100.7 (+0.7)\n"
            "-# ETR n/a · FL n/a\n"
            "```diff\n"
            "  POS PLAYER  TM SAL  PTS\n"
            "  PG  A       T  5.0 50.0\n"
            "+ SG  C       T  5.1 50.7\n"
            "\n"
            "- SG  B       T  5.1 50.0\n"
            "```"
            "\n───\n```diff\n+ IN  C\n- OUT B\n```"
        )
    ]
    assert store.load() == {METRIC: metric_state(new, new, projections={})}


def test_data_age_line_is_measured_from_the_clock() -> None:
    new = lineup(METRIC, [("A", 50.0), ("C", 60.0)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})

    bot = RecordingSender()
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        etr_last_updated=FIXED_NOW - timedelta(minutes=5),
        flabs_last_updated=FIXED_NOW - timedelta(hours=2),
    )

    assert bot.messages == [swap_message(60.0, data_age="ETR 5m · FL 2h")]


def test_metric_missing_from_run_keeps_its_stored_state() -> None:
    fl_lineup = lineup(FL_METRIC, [("A", 48.0), ("D", 47.0)])
    fl_state = metric_state(
        fl_lineup,
        fl_lineup,
        projections={"A": {"points": 48.0, "minutes": 30.0}},
        pending=False,
    )
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD), FL_METRIC: fl_state})
    new = lineup(METRIC, [("A", 50.0), ("C", 50.7)])

    bot = RecordingSender()
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True, FL_METRIC: True},
    )

    assert bot.messages == [swap_message(50.7)]
    assert store.load() == {
        METRIC: metric_state(new, new, projections={}),
        FL_METRIC: metric_state(
            lineup(FL_METRIC, [("A", 48.0), ("D", 47.0)]),
            lineup(FL_METRIC, [("A", 48.0), ("D", 47.0)]),
            projections={"A": {"points": 48.0, "minutes": 30.0}},
            pending=False,
        ),
    }


def test_metric_missing_from_notify_lineups_uses_its_notify_default() -> None:
    fl_old = lineup(FL_METRIC, [("A", 50.0), ("B", 50.0)])
    new_fl = lineup(FL_METRIC, [("A", 50.0), ("C", 60.0)])
    new_averaged = lineup(AVERAGED_METRIC, [("A", 50.0), ("D", 55.0)])
    store = InMemoryNotificationStateStore(
        {FL_METRIC: metric_state(fl_old, fl_old), AVERAGED_METRIC: metric_state(AVERAGED_OLD, AVERAGED_OLD)}
    )

    bot = RecordingSender()
    # The config names neither FL (notify default off) nor Averaged (notify default on).
    run_pipeline(
        store=store,
        optimal_lineups={FL_METRIC: new_fl, AVERAGED_METRIC: new_averaged},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
    )

    assert bot.messages == [AVERAGED_SWAP_MESSAGE]
    assert store.load() == {
        FL_METRIC: metric_state(new_fl, fl_old),
        AVERAGED_METRIC: metric_state(new_averaged, new_averaged, projections={}),
    }


def test_delta_threshold_logs_sent_with_debug_when_under_threshold(caplog) -> None:
    new = lineup(METRIC, [("A", 50.0), ("C", 50.4)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert bot.messages == [
        "DEBUG: Sent despite delta threshold (|delta|=0.40 <= threshold=0.50); "
        "this would normally be suppressed.\n\n" + swap_message(50.4)
    ]
    assert store.load() == {METRIC: metric_state(new, new, projections={})}
    assert (
        "Sending debug visibility lineup notification for ETR DK Points: |delta|=0.40 <= threshold=0.50."
        in caplog.messages
    )


def test_delta_threshold_logs_sent_when_over_threshold(caplog) -> None:
    new = lineup(METRIC, [("A", 50.0), ("C", 50.7)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert bot.messages == [swap_message(50.7)]
    assert "Sending lineup notification for ETR DK Points: |delta|=0.70 > threshold=0.50." in caplog.messages


def test_send_decision_and_headline_use_the_same_opto_total(caplog) -> None:
    """Both read the Opto's stored total, which wins over its players' sum (101.0 here)."""
    new = cast(LineupResult, {**lineup(METRIC, [("A", 50.0), ("C", 51.0)]), f"Total {METRIC}": 107.0})
    store = InMemoryNotificationStateStore({METRIC: metric_state(OLD, OLD)})
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = RecordingSender()
    run_pipeline(
        store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True}
    )

    assert (
        "Lineup notification delta decision for ETR DK Points: baseline=100.00, new=107.00, delta=+7.00, "
        "threshold=0.50, notify=True, reason=threshold_exceeded."
    ) in caplog.messages
    assert bot.messages[0].splitlines()[0] == "🚨 **ETR Opto** · 1 swap ↗ 107.0 (+7.0)"


@pytest.mark.parametrize(
    ("send_notifications", "notify_lineups"),
    [
        pytest.param(False, {METRIC: True}, id="dry_run"),
        pytest.param(True, {METRIC: False}, id="muted_metric"),
    ],
)
def test_missing_baseline_while_unsent_sets_pending_bootstrap(
    send_notifications: bool, notify_lineups: dict[str, bool]
) -> None:
    current = lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(current, None)})

    bot = RecordingSender()
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=send_notifications,
        notify_lineups=notify_lineups,
    )

    assert bot.messages == []
    assert store.load() == {METRIC: metric_state(new, None, pending=True)}


def test_reenabled_same_players_sends_pending_bootstrap_once() -> None:
    current = lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    store = InMemoryNotificationStateStore({METRIC: metric_state(current, None, pending=True)})

    bot = RecordingSender()
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: current},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
    )
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: current},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
    )

    assert bot.messages == [
        (
            "**ETR Opto** ↗ 100.2 (+0.0)\n-# ETR n/a · FL n/a\n```diff\n"
            "  POS PLAYER  TM SAL  PTS\n"
            "  PG  A       T  5.0 50.0\n"
            "  SG  C       T  5.1 50.2\n```"
        )
    ]
    assert store.load() == {METRIC: metric_state(current, current, projections={})}


def test_averaged_notification_says_same_as_etr_when_optos_match() -> None:
    etr_lineup = lineup(METRIC, [("A", 40.0), ("B", 39.0)])
    averaged_lineup = lineup(AVERAGED_METRIC, [("A", 39.5), ("B", 39.5)])
    store = InMemoryNotificationStateStore()

    bot = RecordingSender()
    run_pipeline(
        store=store,
        optimal_lineups={METRIC: etr_lineup, AVERAGED_METRIC: averaged_lineup},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: False, AVERAGED_METRIC: True},
    )

    assert bot.messages == [
        (
            "**ETR/FL Averaged Opto** 79.0\n"
            "-# ETR n/a · FL n/a\n"
            "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."
        )
    ]
    assert store.load() == {
        METRIC: metric_state(etr_lineup, None, pending=True),
        AVERAGED_METRIC: metric_state(averaged_lineup, averaged_lineup, projections={}),
    }
