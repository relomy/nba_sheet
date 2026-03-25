from __future__ import annotations

import logging
from typing import Any, cast

from nba_sheet.services import lineup_handler, notifications_pipeline
from nba_sheet.services.types import LineupResult, NotificationStateByMetric, OptimalLineups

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


def _run(
    *,
    optimal_lineups: OptimalLineups,
    bot: _BotFake,
    send_notifications: bool,
    notify_lineups: dict[str, bool],
    threshold: float = 0.5,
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
    )


def test_same_players_updates_current_without_notify(temp_lineup_file, temp_metric_cache, monkeypatch) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.2), ("B", 49.9)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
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


def test_changed_players_exact_zero_delta_stays_suppressed(
    temp_lineup_file, temp_metric_cache, monkeypatch
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.0)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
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


def test_changed_players_tiny_delta_noise_stays_suppressed(
    temp_lineup_file, temp_metric_cache, monkeypatch
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.000000000001)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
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


def test_delta_threshold_logs_sent_with_debug_when_under_threshold(
    temp_lineup_file, temp_metric_cache, monkeypatch, caplog
) -> None:
    old = _lineup(METRIC, [("A", 50.0), ("B", 50.0)])
    new = _lineup(METRIC, [("A", 50.0), ("C", 50.4)])
    state: NotificationStateByMetric = {
        METRIC: {
            "current_lineup": old,
            "last_notified_lineup": old,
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
        "Sending debug visibility lineup notification for ETR DK Points" in record.message
        for record in caplog.records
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
