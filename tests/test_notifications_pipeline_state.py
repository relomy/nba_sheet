from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, cast

import pytest

from nba_sheet.services import lineup_handler, notifications_pipeline
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    LineupResult,
    NotificationStateByMetric,
    OptimalLineups,
)

METRIC = "ETR DK Points"
AVERAGED_METRIC = "Averaged DK Points"


class _BotFake:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_message(self, message: str) -> None:
        self.messages.append(message)


def _lineup(metric: str, entries: list[tuple[str, float]]) -> LineupResult:
    positions = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    lineup = []
    for idx, (name, points) in enumerate(entries):
        lineup.append(
            {
                "Name": name,
                "Position": positions[idx % len(positions)],
                "Team": "T",
                "Salary": 5000 + (100 * idx),
                "Minutes": 30.0,
                metric: points,
            }
        )
    return {
        "Lineup": lineup,
        "Total Salary": sum(int(player["Salary"]) for player in lineup),
        f"Total {metric}": sum(points for _, points in entries),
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
    optimal_lineups: OptimalLineups,
    bot: _BotFake,
    send_notifications: bool,
    notify_lineups: dict[str, bool],
    threshold: float = 0.5,
    etr_topn_analysis: EtrTopNAnalysis | None = None,
    topn_structure_notification_enabled: bool = True,
    topn_structure_notification_cooldown_minutes: int = 15,
    topn_structure_exposure_move_threshold: float = 20.0,
    topn_structure_stabilization_runs: int = 2,
) -> None:
    notifications_pipeline.handle_notifications_and_changes(
        optimal_lineups=optimal_lineups,
        bot=cast(Any, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups=notify_lineups,
        send_notifications=send_notifications,
        etr_last_updated=None,
        flabs_last_updated=None,
        flabs_status="available",
        lineup_notification_delta_threshold=threshold,
        etr_topn_analysis=cast(Any, etr_topn_analysis),
        topn_structure_notification_enabled=topn_structure_notification_enabled,
        topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
        topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
        topn_structure_stabilization_runs=topn_structure_stabilization_runs,
    )


def test_same_players_updates_current_without_notify(temp_lineup_file, temp_metric_cache, monkeypatch) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.2), ("B", 49.9)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert bot.messages == []
    assert saved["current_lineup"] == new
    assert saved["last_notified_lineup"] == old
    assert saved["pending_bootstrap_notification"] is False


def test_changed_players_subthreshold_sends_debug_notification_and_advances_baseline(
    temp_lineup_file, temp_metric_cache, monkeypatch
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.4)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert len(bot.messages) == 1
    assert "DEBUG: Sent despite delta threshold" in bot.messages[0]
    assert saved["current_lineup"] == new
    assert saved["last_notified_lineup"] == new
    assert saved["pending_bootstrap_notification"] is False


def test_changed_players_exact_zero_delta_stays_suppressed(temp_lineup_file, temp_metric_cache, monkeypatch) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.0)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert bot.messages == []
    assert saved["current_lineup"] == new
    assert saved["last_notified_lineup"] == old
    assert saved["pending_bootstrap_notification"] is False


def test_changed_players_tiny_delta_noise_stays_suppressed(temp_lineup_file, temp_metric_cache, monkeypatch) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.000000000001)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert bot.messages == []
    assert saved["current_lineup"] == new
    assert saved["last_notified_lineup"] == old
    assert saved["pending_bootstrap_notification"] is False


def test_changed_players_over_threshold_notifies_and_advances_baseline(
    temp_lineup_file, temp_metric_cache, monkeypatch
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.7)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert bot.messages == ["msg"]
    assert saved["current_lineup"] == new
    assert saved["last_notified_lineup"] == new
    assert saved["pending_bootstrap_notification"] is False


def test_topn_state_is_persisted_even_when_bot_send_is_suppressed(temp_lineup_file, temp_metric_cache) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))

    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: old},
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


def test_topn_send_failure_does_not_commit_sent_state(temp_lineup_file, temp_metric_cache) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    class _FailingBot(_BotFake):
        def send_message(self, message: str) -> None:
            raise RuntimeError("discord down")

    bot = _FailingBot()

    with pytest.raises(RuntimeError, match="discord down"):
        _run(
            optimal_lineups={METRIC: old},
            bot=bot,
            send_notifications=True,
            notify_lineups={METRIC: False},
            etr_topn_analysis=current_topn,
            topn_structure_notification_enabled=True,
            topn_structure_notification_cooldown_minutes=15,
            topn_structure_exposure_move_threshold=5.0,
            topn_structure_stabilization_runs=2,
        )

    saved_topn_state = topn_state.load_notification_state()
    assert saved_topn_state["last_sent_topn_snapshot"] == build_topn_structure_snapshot(baseline_topn)
    assert saved_topn_state["last_topn_alert_sent_at"] == datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)


def test_metric_state_is_saved_after_each_metric_send(temp_lineup_file, temp_metric_cache) -> None:
    old = {
        METRIC: _lineup(METRIC, [("A", 50.0), ("B", 50.0)]),
        AVERAGED_METRIC: _lineup(AVERAGED_METRIC, [("A", 50.0), ("B", 50.0)]),
    }
    state: NotificationStateByMetric = {
        metric: {
            "current_lineup": lineup,
            "last_notified_lineup": lineup,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
        for metric, lineup in old.items()
    }
    lineup_handler.save_notification_state(state)
    new: OptimalLineups = {
        METRIC: _lineup(METRIC, [("A", 50.0), ("C", 60.0)]),
        AVERAGED_METRIC: _lineup(AVERAGED_METRIC, [("A", 50.0), ("C", 60.0)]),
    }
    notify_lineups = {METRIC: True, AVERAGED_METRIC: True}

    class _FailOnAveragedBot(_BotFake):
        def send_message(self, message: str) -> None:
            if "Averaged" in message:
                raise RuntimeError("averaged send failed")
            super().send_message(message)

    first_run_bot = _FailOnAveragedBot()
    with pytest.raises(RuntimeError, match="averaged send failed"):
        _run(optimal_lineups=new, bot=first_run_bot, send_notifications=True, notify_lineups=notify_lineups)

    assert len(first_run_bot.messages) == 1
    saved = lineup_handler.load_notification_state()
    assert saved[METRIC]["last_notified_lineup"] == new[METRIC]
    assert saved[AVERAGED_METRIC]["last_notified_lineup"] == old[AVERAGED_METRIC]

    second_run_bot = _BotFake()
    _run(optimal_lineups=new, bot=second_run_bot, send_notifications=True, notify_lineups=notify_lineups)

    assert len(second_run_bot.messages) == 1
    assert "Averaged" in second_run_bot.messages[0]
    saved = lineup_handler.load_notification_state()
    assert saved[AVERAGED_METRIC]["last_notified_lineup"] == new[AVERAGED_METRIC]


def test_delta_threshold_logs_sent_with_debug_when_under_threshold(
    temp_lineup_file, temp_metric_cache, monkeypatch, caplog
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.4)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    assert len(bot.messages) == 1
    assert "DEBUG: Sent despite delta threshold" in bot.messages[0]
    assert any(
        "Sending debug visibility lineup notification for ETR DK Points" in record.message for record in caplog.records
    )


def test_delta_threshold_logs_sent_when_over_threshold(
    temp_lineup_file, temp_metric_cache, monkeypatch, caplog
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.7)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )
    caplog.set_level(logging.INFO, logger="nba_sheet.services.notifications_pipeline")

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    assert bot.messages == ["msg"]
    assert any("Sending lineup notification for ETR DK Points" in record.message for record in caplog.records)


def test_missing_baseline_disabled_sets_pending_bootstrap(temp_lineup_file, temp_metric_cache, monkeypatch) -> None:
    current = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": current,
            "last_notified_lineup": None,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: new},
        bot=bot,
        send_notifications=False,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert bot.messages == []
    assert saved["current_lineup"] == new
    assert saved["last_notified_lineup"] is None
    assert saved["pending_bootstrap_notification"] is True


def test_reenabled_same_players_sends_pending_bootstrap_once(temp_lineup_file, temp_metric_cache, monkeypatch) -> None:
    current = _lineup(METRIC, [("A", 50.0), ("C", 50.2)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": current,
            "last_notified_lineup": None,
            "last_notified_projections": None,
            "pending_bootstrap_notification": True,
        }
    }
    lineup_handler.save_notification_state(state)

    monkeypatch.setattr(
        notifications_pipeline,
        "generate_compact_change_notifications",
        lambda *args, **kwargs: ["msg"],
    )

    bot = _BotFake()
    _run(
        optimal_lineups={METRIC: current},
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: True},
        threshold=0.5,
    )

    saved = lineup_handler.load_notification_state()[METRIC]
    assert bot.messages == ["msg"]
    assert saved["current_lineup"] == current
    assert saved["last_notified_lineup"] == current
    assert saved["pending_bootstrap_notification"] is False


def test_averaged_notification_preserves_same_as_etr_annotation(
    temp_lineup_file, temp_metric_cache, monkeypatch
) -> None:
    etr_lineup = _lineup(METRIC, [("A", 40.0), ("B", 39.0)])
    averaged_lineup = _lineup(AVERAGED_METRIC, [("A", 39.5), ("B", 39.5)])
    captured: dict[str, list[dict[str, Any]]] = {}

    def _capture(changes: list[dict[str, Any]], **kwargs: Any) -> list[str]:
        metric = str(changes[0]["metric"])
        captured[metric] = changes
        return ["msg"]

    monkeypatch.setattr(notifications_pipeline, "generate_compact_change_notifications", _capture)

    bot = _BotFake()
    _run(
        optimal_lineups={
            METRIC: etr_lineup,
            AVERAGED_METRIC: averaged_lineup,
        },
        bot=bot,
        send_notifications=True,
        notify_lineups={METRIC: False, AVERAGED_METRIC: True},
        threshold=0.5,
    )

    averaged_changes = captured[AVERAGED_METRIC]
    assert bool(averaged_changes[0].get("same_as_etr")) is True
