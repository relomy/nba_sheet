"""Notifications pipeline state tests: Top-N persistence and failure retry."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import cast

import pytest

from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import EtrTopNAnalysis, OptimalLineups
from tests.lineup_notification_helpers import (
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
    _lineup,
    _metric_state,
    _run,
    _swap_message,
    _temp_topn_state_file,  # noqa: F401 - autouse fixture
)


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
