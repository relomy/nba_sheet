from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import notifications_pipeline
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    LineupResult,
    MetricNotificationState,
    OptimalLineups,
)
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)

METRIC = "ETR DK Points"
AVERAGED_METRIC = "Averaged DK Points"
FL_METRIC = "FL DK Points"


def _lineup(metric: str, entries: list[tuple[str, float]]) -> LineupResult:
    positions = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    return opto(
        metric,
        [
            lineup_entry(metric, name, positions[idx % len(positions)], points, team="T", salary=5000 + (100 * idx))
            for idx, (name, points) in enumerate(entries)
        ],
    )


def _metric_state(
    current: LineupResult,
    last_notified: LineupResult | None,
    *,
    projections: dict | None = None,
    pending: bool = False,
    undelivered: bool = False,
) -> MetricNotificationState:
    return {
        "current_lineup": current,
        "last_notified_lineup": last_notified,
        "last_notified_projections": projections,
        "pending_bootstrap_notification": pending,
        "undelivered": undelivered,
        "undelivered_debug_note": None,
    }


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def _topn_analysis(
    *,
    core_locks: list[str] | None = None,
    must_haves: list[str] | None = None,
    strong_pool: list[str] | None = None,
    exposures: list[dict[str, object]] | None = None,
) -> EtrTopNAnalysis:
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": 5,
            "found_count": 5,
            "min_lineup_diff": 2,
            "must_have_min_appearances": 3,
            "core_locks": core_locks or [],
            "must_haves": must_haves or [],
            "strong_pool": strong_pool or [],
            "exposures": exposures
            or [
                {
                    "name": "Alpha",
                    "team": "MIN",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 75.0,
                    "avg_points": 35.0,
                }
            ],
            "ranked_lineups": [],
            "warning": None,
        },
    )


def _seed_topn_state(snapshot: EtrTopNAnalysis, *, alert_sent_at: datetime) -> None:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = snapshot
    state["last_topn_alert_sent_at"] = alert_sent_at
    topn_state.save_notification_state(state)


def _run(
    *,
    store: InMemoryNotificationStateStore,
    optimal_lineups: OptimalLineups,
    bot: RecordingSender,
    send_notifications: bool,
    notify_lineups: dict[str, bool],
    threshold: float = 0.5,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
    etr_topn_analysis: EtrTopNAnalysis | None = None,
    topn_structure_notification_enabled: bool = True,
    topn_structure_notification_cooldown_minutes: int = 15,
    topn_structure_exposure_move_threshold: float = 20.0,
    topn_structure_stabilization_runs: int = 2,
) -> None:
    notifications_pipeline.handle_notifications_and_changes(
        optimal_lineups=optimal_lineups,
        bot=cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups=notify_lineups,
        send_notifications=send_notifications,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        flabs_status="available",
        lineup_notification_delta_threshold=threshold,
        state_store=store,
        clock=FixedClock(),
        etr_topn_analysis=cast(Any, etr_topn_analysis),
        topn_structure_notification_enabled=topn_structure_notification_enabled,
        topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
        topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
        topn_structure_stabilization_runs=topn_structure_stabilization_runs,
    )


def _swap_message(new_points: float, *, data_age: str = "ETR n/a · FL n/a") -> str:
    """The ETR message for an A + B -> A + C swap, where C scores ``new_points`` (no projection tables, so no deltas)."""
    delta = new_points - 50.0
    alert = "🚨 " if abs(delta) >= 5.0 else ""
    return (
        f"{alert}**ETR Opto** · 1 swap {'↗' if delta >= 0 else '↘'} {50.0 + new_points:.1f} ({delta:+.1f})\n"
        f"-# {data_age}\n"
        "```diff\n"
        "  POS PLAYER  TM SAL  PTS\n"
        "  PG  A       T  5.0 50.0\n"
        f"+ SG  C       T  5.1 {new_points:4.1f}\n"
        "- SG  B       T  5.1 50.0\n"
        "```\n───\n```diff\n+ IN  C\n- OUT B\n```"
    )


OLD = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param([("A", 50.2), ("B", 49.9)], id="under_threshold"),
        pytest.param([("A", 50.6), ("B", 50.0)], id="over_threshold"),
    ],
)
def test_same_players_updates_current_without_notify(entries: list[tuple[str, float]]) -> None:
    new = _lineup(METRIC, entries)
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    bot = RecordingSender()
    _run(store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True})

    assert bot.messages == []
    assert store.load() == {METRIC: _metric_state(new, OLD)}


def test_first_run_bootstraps_regardless_of_threshold() -> None:
    store = InMemoryNotificationStateStore()

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: OLD},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=500.0,
    )

    assert bot.messages == [
        "**ETR Opto** 100.0\n-# ETR n/a · FL n/a\n```diff\n"
        "  POS PLAYER  TM SAL  PTS\n"
        "+ PG  A       T  5.0 50.0\n"
        "+ SG  B       T  5.1 50.0\n```",
    ]
    assert store.load() == {METRIC: _metric_state(OLD, OLD, projections={})}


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
    new = _lineup(METRIC, [("A", 50.0), ("C", new_points)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    bot = RecordingSender()
    _run(store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True})

    assert bot.messages == [
        f"DEBUG: Sent despite delta threshold (|delta|={delta_text} <= threshold=0.50); "
        "this would normally be suppressed.\n\n" + _swap_message(new_points)
    ]
    assert store.load() == {METRIC: _metric_state(new, new, projections={})}


@pytest.mark.parametrize(
    "new_points",
    [
        pytest.param(50.0, id="exact_zero"),
        pytest.param(50.000000000001, id="tiny_noise"),
    ],
)
def test_changed_players_with_zero_total_change_stays_suppressed(new_points: float) -> None:
    new = _lineup(METRIC, [("A", 50.0), ("C", new_points)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    bot = RecordingSender()
    _run(store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True})

    assert bot.messages == []
    assert store.load() == {METRIC: _metric_state(new, OLD)}


def test_changed_players_over_threshold_notifies_and_advances_baseline() -> None:
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.7)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    bot = RecordingSender()
    _run(store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True})

    assert bot.messages == [
        (
            "**ETR Opto** · 1 swap ↗ 100.7 (+0.7)\n"
            "-# ETR n/a · FL n/a\n"
            "```diff\n"
            "  POS PLAYER  TM SAL  PTS\n"
            "  PG  A       T  5.0 50.0\n"
            "+ SG  C       T  5.1 50.7\n"
            "- SG  B       T  5.1 50.0\n"
            "```"
            "\n───\n```diff\n+ IN  C\n- OUT B\n```"
        )
    ]
    assert store.load() == {METRIC: _metric_state(new, new, projections={})}


def test_data_age_line_is_measured_from_the_clock() -> None:
    new = _lineup(METRIC, [("A", 50.0), ("C", 60.0)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        etr_last_updated=FIXED_NOW - timedelta(minutes=5),
        flabs_last_updated=FIXED_NOW - timedelta(hours=2),
    )

    assert bot.messages == [_swap_message(60.0, data_age="ETR 5m · FL 2h")]


def test_metric_missing_from_run_keeps_its_stored_state() -> None:
    fl_lineup = _lineup(FL_METRIC, [("A", 48.0), ("D", 47.0)])
    fl_state = _metric_state(
        fl_lineup,
        fl_lineup,
        projections={"A": {"points": 48.0, "minutes": 30.0}},
        pending=False,
    )
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD), FL_METRIC: fl_state})
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.7)])

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True, FL_METRIC: True},
    )

    assert bot.messages == [_swap_message(50.7)]
    assert store.load() == {
        METRIC: _metric_state(new, new, projections={}),
        FL_METRIC: _metric_state(
            _lineup(FL_METRIC, [("A", 48.0), ("D", 47.0)]),
            _lineup(FL_METRIC, [("A", 48.0), ("D", 47.0)]),
            projections={"A": {"points": 48.0, "minutes": 30.0}},
            pending=False,
        ),
    }


def test_topn_state_is_persisted_even_when_bot_send_is_suppressed() -> None:
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))

    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: OLD},
        bot=bot,
        send_notifications=False,
        notify_lineups={METRIC: False},
        etr_topn_analysis=current_topn,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    saved_topn_state = topn_state.load_notification_state()
    assert bot.messages == []
    assert saved_topn_state["last_sent_topn_snapshot"] == build_topn_structure_snapshot(baseline_topn)
    assert saved_topn_state["last_topn_alert_sent_at"] == datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)
    assert saved_topn_state["pending_stabilization"] == topn_state.default_stabilization_state()
    assert saved_topn_state["deferred_cooldown"] == topn_state.default_cooldown_state()


def test_topn_send_failure_keeps_its_saved_state_so_the_next_run_decides_again(caplog) -> None:
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})

    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    def run(bot: RecordingSender) -> None:
        _run(
            store=store,
            optimal_lineups={METRIC: OLD},
            bot=bot,
            send_notifications=True,
            notify_lineups={METRIC: False},
            etr_topn_analysis=current_topn,
            topn_structure_notification_enabled=True,
            topn_structure_notification_cooldown_minutes=15,
            topn_structure_exposure_move_threshold=5.0,
            topn_structure_stabilization_runs=2,
        )

    failing_bot = RecordingSender(fail_on_calls=(1,))
    with caplog.at_level(logging.ERROR):
        run(failing_bot)

    assert _failure_lines(caplog) == ["NOTIFICATION_FAILURE notification=Top-N error=send 1 failed"]
    saved_topn_state = topn_state.load_notification_state()
    assert saved_topn_state["last_sent_topn_snapshot"] == build_topn_structure_snapshot(baseline_topn)
    assert saved_topn_state["last_topn_alert_sent_at"] == datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)

    next_run_bot = RecordingSender()
    run(next_run_bot)

    assert next_run_bot.messages == failing_bot.failed_messages
    assert topn_state.load_notification_state()["last_sent_topn_snapshot"] == build_topn_structure_snapshot(
        current_topn
    )


def _failure_lines(caplog) -> list[str]:
    return [record.getMessage() for record in caplog.records if "NOTIFICATION_FAILURE" in record.getMessage()]


AVERAGED_OLD = _lineup(AVERAGED_METRIC, [("A", 50.0), ("B", 50.0)])
AVERAGED_SWAP_MESSAGE = (
    "🚨 **ETR/FL Averaged Opto** · 1 swap ↗ 105.0 (+5.0)\n"
    "-# ETR n/a · FL n/a\n"
    "```diff\n"
    "  POS PLAYER  TM SAL  PTS\n"
    "  PG  A       T  5.0 50.0\n"
    "+ SG  D       T  5.1 55.0\n"
    "- SG  B       T  5.1 50.0\n"
    "```"
    "\n───\n```diff\n+ IN  D\n- OUT B\n```"
)


FL_OLD = _lineup(FL_METRIC, [("A", 50.0), ("B", 50.0)])
FL_SWAP_MESSAGE = (
    "**FL Opto** · 1 swap ↗ 102.0 (+2.0)\n"
    "-# ETR n/a · FL n/a\n"
    "```diff\n"
    "  POS PLAYER  TM SAL  PTS\n"
    "  PG  A       T  5.0 50.0\n"
    "+ SG  E       T  5.1 52.0\n"
    "- SG  B       T  5.1 50.0\n"
    "```"
    "\n───\n```diff\n+ IN  E\n- OUT B\n```"
)


def test_failed_metric_send_keeps_its_baseline_and_the_next_run_resends_it(caplog) -> None:
    store = InMemoryNotificationStateStore(
        {
            METRIC: _metric_state(OLD, OLD),
            AVERAGED_METRIC: _metric_state(AVERAGED_OLD, AVERAGED_OLD),
            FL_METRIC: _metric_state(FL_OLD, FL_OLD),
        }
    )
    new_etr = _lineup(METRIC, [("A", 50.0), ("C", 60.0)])
    new_averaged = _lineup(AVERAGED_METRIC, [("A", 50.0), ("D", 55.0)])
    new_fl = _lineup(FL_METRIC, [("A", 50.0), ("E", 52.0)])
    new: OptimalLineups = {METRIC: new_etr, AVERAGED_METRIC: new_averaged, FL_METRIC: new_fl}
    notify_lineups = {METRIC: True, AVERAGED_METRIC: True, FL_METRIC: True}
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    def run(bot: RecordingSender) -> None:
        _run(
            store=store,
            optimal_lineups=new,
            bot=bot,
            send_notifications=True,
            notify_lineups=notify_lineups,
            etr_topn_analysis=current_topn,
            topn_structure_exposure_move_threshold=5.0,
        )

    first_run_bot = RecordingSender(fail_on_calls=(2,))
    with caplog.at_level(logging.ERROR):
        run(first_run_bot)

    assert _failure_lines(caplog) == ["NOTIFICATION_FAILURE notification=Averaged DK Points error=send 2 failed"]
    assert first_run_bot.failed_messages == [AVERAGED_SWAP_MESSAGE]
    assert first_run_bot.messages == [
        _swap_message(60.0),
        FL_SWAP_MESSAGE,
        "```diff\nTop-5 · 5/5 · min diff 2\nMUST Alpha\n```",
    ]
    assert store.load() == {
        METRIC: _metric_state(new_etr, new_etr, projections={}),
        AVERAGED_METRIC: _metric_state(new_averaged, AVERAGED_OLD, undelivered=True),
        FL_METRIC: _metric_state(new_fl, new_fl, projections={}),
    }
    assert topn_state.load_notification_state()["last_sent_topn_snapshot"] == build_topn_structure_snapshot(
        current_topn
    )

    second_run_bot = RecordingSender()
    run(second_run_bot)

    assert second_run_bot.messages == [AVERAGED_SWAP_MESSAGE]
    assert store.load() == {
        METRIC: _metric_state(new_etr, new_etr, projections={}),
        AVERAGED_METRIC: _metric_state(new_averaged, new_averaged, projections={}),
        FL_METRIC: _metric_state(new_fl, new_fl, projections={}),
    }


def test_metric_missing_from_notify_lineups_uses_its_notify_default() -> None:
    fl_old = _lineup(FL_METRIC, [("A", 50.0), ("B", 50.0)])
    new_fl = _lineup(FL_METRIC, [("A", 50.0), ("C", 60.0)])
    new_averaged = _lineup(AVERAGED_METRIC, [("A", 50.0), ("D", 55.0)])
    store = InMemoryNotificationStateStore(
        {FL_METRIC: _metric_state(fl_old, fl_old), AVERAGED_METRIC: _metric_state(AVERAGED_OLD, AVERAGED_OLD)}
    )

    bot = RecordingSender()
    # The config names neither FL (notify default off) nor Averaged (notify default on).
    _run(
        store=store,
        optimal_lineups={FL_METRIC: new_fl, AVERAGED_METRIC: new_averaged},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
    )

    assert bot.messages == [AVERAGED_SWAP_MESSAGE]
    assert store.load() == {
        FL_METRIC: _metric_state(new_fl, fl_old),
        AVERAGED_METRIC: _metric_state(new_averaged, new_averaged, projections={}),
    }


def test_delta_threshold_logs_sent_with_debug_when_under_threshold(caplog) -> None:
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.4)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = RecordingSender()
    _run(store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True})

    assert bot.messages == [
        "DEBUG: Sent despite delta threshold (|delta|=0.40 <= threshold=0.50); "
        "this would normally be suppressed.\n\n" + _swap_message(50.4)
    ]
    assert store.load() == {METRIC: _metric_state(new, new, projections={})}
    assert (
        "Sending debug visibility lineup notification for ETR DK Points: |delta|=0.40 <= threshold=0.50."
        in caplog.messages
    )


def test_delta_threshold_logs_sent_when_over_threshold(caplog) -> None:
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.7)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(OLD, OLD)})
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = RecordingSender()
    _run(store=store, optimal_lineups={METRIC: new}, bot=bot, send_notifications=True, notify_lineups={METRIC: True})

    assert bot.messages == [_swap_message(50.7)]
    assert "Sending lineup notification for ETR DK Points: |delta|=0.70 > threshold=0.50." in caplog.messages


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
    current = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(current, None)})

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=send_notifications,
        notify_lineups=notify_lineups,
    )

    assert bot.messages == []
    assert store.load() == {METRIC: _metric_state(new, None, pending=True)}


def test_reenabled_same_players_sends_pending_bootstrap_once() -> None:
    current = _lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(current, None, pending=True)})

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: current},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
    )
    _run(
        store=store,
        optimal_lineups={METRIC: current},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
    )

    assert bot.messages == [
        "**ETR Opto** ↗ 100.2 (+0.0)\n-# ETR n/a · FL n/a\n```diff\n"
        "  POS PLAYER  TM SAL  PTS\n"
        "  PG  A       T  5.0 50.0\n"
        "  SG  C       T  5.1 50.2\n```"
    ]
    assert store.load() == {METRIC: _metric_state(current, current, projections={})}


def test_failed_pending_bootstrap_send_stays_pending_and_the_next_run_resends_it(caplog) -> None:
    current = _lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    store = InMemoryNotificationStateStore({METRIC: _metric_state(current, None, pending=True)})

    def run(bot: RecordingSender) -> None:
        _run(
            store=store,
            optimal_lineups={METRIC: current},
            bot=bot,
            send_notifications=True,
            notify_lineups={METRIC: True},
        )

    failing_bot = RecordingSender(fail_on_calls=(1,))
    with caplog.at_level(logging.ERROR):
        run(failing_bot)

    assert _failure_lines(caplog) == ["NOTIFICATION_FAILURE notification=ETR DK Points error=send 1 failed"]
    assert store.load() == {METRIC: _metric_state(current, None, pending=True, undelivered=True)}

    next_run_bot = RecordingSender()
    run(next_run_bot)

    assert next_run_bot.messages == [
        "**ETR Opto** ↗ 100.2 (+0.0)\n-# ETR n/a · FL n/a\n```diff\n"
        "  POS PLAYER  TM SAL  PTS\n"
        "  PG  A       T  5.0 50.0\n"
        "  SG  C       T  5.1 50.2\n```"
    ]
    assert store.load() == {METRIC: _metric_state(current, current, projections={})}


def test_averaged_notification_says_same_as_etr_when_optos_match() -> None:
    etr_lineup = _lineup(METRIC, [("A", 40.0), ("B", 39.0)])
    averaged_lineup = _lineup(AVERAGED_METRIC, [("A", 39.5), ("B", 39.5)])
    store = InMemoryNotificationStateStore()

    bot = RecordingSender()
    _run(
        store=store,
        optimal_lineups={METRIC: etr_lineup, AVERAGED_METRIC: averaged_lineup},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: False, AVERAGED_METRIC: True},
    )

    assert bot.messages == [
        "**ETR/FL Averaged Opto** 79.0\n"
        "-# ETR n/a · FL n/a\n"
        "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."
    ]
    assert store.load() == {
        METRIC: _metric_state(etr_lineup, None, pending=True),
        AVERAGED_METRIC: _metric_state(averaged_lineup, averaged_lineup, projections={}),
    }


class _UnwritableStore(InMemoryNotificationStateStore):
    def save(self, state) -> None:
        raise OSError("disk full")


def test_failed_state_save_after_one_metric_stops_the_run_before_the_next_metric_sends() -> None:
    etr_lineup = _lineup(METRIC, [("A", 40.0), ("B", 39.0)])
    averaged_lineup = _lineup(AVERAGED_METRIC, [("C", 39.5), ("D", 39.5)])
    bot = RecordingSender()

    with pytest.raises(OSError, match="disk full"):
        _run(
            store=_UnwritableStore(),
            optimal_lineups={METRIC: etr_lineup, AVERAGED_METRIC: averaged_lineup},
            bot=bot,
            send_notifications=True,
            notify_lineups={METRIC: True, AVERAGED_METRIC: True},
        )

    assert bot.messages == [
        "**ETR Opto** 79.0\n-# ETR n/a · FL n/a\n```diff\n"
        "  POS PLAYER  TM SAL  PTS\n"
        "+ PG  A       T  5.0 40.0\n"
        "+ SG  B       T  5.1 39.0\n```",
    ]
