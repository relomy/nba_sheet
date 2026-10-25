from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import cast

from dfs_common.discord import WebhookSender

from nba_sheet.services import notifications_pipeline
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import LineupResult, OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
)
from tests.notifications_pipeline_helpers import (
    _etr_optimal,
    _player,
    _seed_topn_state,
    _temp_topn_state_file,  # noqa: F401
    _topn_analysis,
)


def test_notifications_use_last_sent_baseline_when_intermediate_run_not_sent() -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    notify_lineups = {"ETR DK Points": True}

    lineup_a = [
        _player("D. Jenkins", "PG", 31.7, 5500),
        _player("L. Shamet", "SG", 19.4, 3600),
        _player("D. Avdija", "SF", 44.5, 8400),
        _player("K. Porzingis", "PF", 32.7, 6200),
        _player("J. Duren", "C", 44.7, 8700),
        _player("B. Hyland", "G", 25.2, 4700),
        _player("N. Reid", "F", 30.7, 5500),
        _player("R. Gobert", "UTIL", 38.0, 7200),
    ]
    lineup_b = [
        _player("D. Jenkins", "PG", 31.8, 5500),
        _player("B. Hyland", "SG", 25.3, 4700),
        _player("D. Avdija", "SF", 44.6, 8400),
        _player("K. Porzingis", "PF", 32.8, 6200),
        _player("J. Duren", "C", 44.8, 8700),
        _player("B. Scheierman", "G", 19.5, 3600),
        _player("N. Reid", "F", 30.8, 5500),
        _player("R. Gobert", "UTIL", 38.1, 7200),
    ]

    # Initial run is sent and becomes baseline.
    handle_notifications_and_changes(
        _etr_optimal(lineup_a),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups=notify_lineups,
        send_notifications=True,
        state_store=store,
        clock=FixedClock(),
    )
    assert len(bot.messages) == 1
    first_message = bot.messages[0]

    # Intermediate run is not sent and should not advance baseline.
    handle_notifications_and_changes(
        _etr_optimal(lineup_b),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups=notify_lineups,
        send_notifications=False,
        state_store=store,
        clock=FixedClock(),
    )
    assert len(bot.messages) == 1

    # Returning to the last sent lineup should produce no new alert.
    handle_notifications_and_changes(
        _etr_optimal(lineup_a),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups=notify_lineups,
        send_notifications=True,
        state_store=store,
        clock=FixedClock(),
    )
    assert bot.messages == [first_message]


def test_topn_notifications_send_independently_of_canonical_notifications(caplog) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    caplog.set_level(logging.INFO)
    handle_notifications_and_changes(
        _etr_optimal([_player("A", "PG", 10.0)]),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups={"ETR DK Points": False},
        send_notifications=True,
        state_store=store,
        clock=FixedClock(),
        etr_topn_analysis=current_topn,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    saved = topn_state.load_notification_state()
    assert len(bot.messages) == 1
    assert bot.messages[0].startswith("```diff\nTop-5 ·")
    assert bot.messages[0].count("```") == 2
    assert bot.messages[0].endswith("\n```")
    assert "Top-N structure notification decision: action=send" in caplog.text
    assert saved["last_sent_topn_snapshot"] == build_topn_structure_snapshot(current_topn)


def test_topn_notifications_defer_during_active_cooldown_then_send_after_cooldown(monkeypatch, caplog) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    start = datetime(2026, 3, 30, 10, 0, tzinfo=timezone.utc)
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    current_topn = _topn_analysis(
        core_locks=["Alpha"],
        must_haves=["Beta", "Delta"],
        strong_pool=["Gamma", "Echo"],
        exposures=[
            {
                "name": "Alpha",
                "team": "MIN",
                "position": "PG",
                "appearances": 4,
                "exposure_pct": 75.0,
                "avg_points": 35.0,
            },
            {
                "name": "Bravo",
                "team": "MIN",
                "position": "SG",
                "appearances": 2,
                "exposure_pct": 55.0,
                "avg_points": 18.0,
            },
        ],
    )

    _seed_topn_state(
        baseline_topn,
        alert_sent_at=start - timedelta(minutes=10),
        cooldown_until=start + timedelta(minutes=15),
    )

    class _FrozenDateTime:
        current = start

        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr(notifications_pipeline, "datetime", _FrozenDateTime)
    caplog.set_level(logging.INFO)

    handle_notifications_and_changes(
        _etr_optimal([_player("A", "PG", 10.0)]),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups={"ETR DK Points": False},
        send_notifications=True,
        state_store=store,
        clock=FixedClock(),
        etr_topn_analysis=current_topn,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    assert len(bot.messages) == 0
    assert "Top-N structure notification decision: action=defer" in caplog.text
    assert topn_state.load_notification_state()["pending_stabilization"]["run_count"] == 1

    _FrozenDateTime.current = start + timedelta(minutes=16)
    handle_notifications_and_changes(
        _etr_optimal([_player("A", "PG", 10.0)]),
        cast(WebhookSender, bot),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        etr_dict={},
        flabs_dict={},
        combined_all_dict={},
        notify_lineups={"ETR DK Points": False},
        send_notifications=True,
        state_store=store,
        clock=FixedClock(),
        etr_topn_analysis=current_topn,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    assert len(bot.messages) == 1
    assert bot.messages[0].startswith("```diff\nTop-5 ·")
    assert bot.messages[0].count("```") == 2
    assert bot.messages[0].endswith("\n```")
    assert "Top-N structure notification decision: action=send" in caplog.text


def test_lineup_entries_keep_no_player_delta_fields_in_state_or_for_the_sheet() -> None:
    store = InMemoryNotificationStateStore()

    def _run(lineup: list[dict[str, object]], etr_points: dict[str, float]) -> OptimalLineups:
        optimal = cast(OptimalLineups, _etr_optimal(lineup))
        optimal["ETR DK Points"]["Total ETR DK Points"] = sum(float(cast(float, p["ETR DK Points"])) for p in lineup)
        handle_notifications_and_changes(
            optimal,
            cast(WebhookSender, RecordingSender()),
            required_players=[],
            ignored_players=[],
            constraint_conflicts=[],
            etr_data_available=True,
            combined_dict={},
            flabs_dict={},
            combined_all_dict={},
            notify_lineups={"ETR DK Points": True},
            send_notifications=True,
            state_store=store,
            clock=FixedClock(),
            etr_dict=cast(
                ProjectionTable,
                {name: {"Name": name, "DK Points": pts, "Minutes": 30.0} for name, pts in etr_points.items()},
            ),
        )
        return optimal

    _run([_player("A", "PG", 10.0), _player("B", "SG", 12.0)], {"A": 10.0, "B": 12.0, "C": 9.0})
    optimal = _run([_player("A", "PG", 11.0), _player("C", "SG", 14.0)], {"A": 11.0, "B": 12.0, "C": 14.0})

    expected_lineup = [_player("A", "PG", 11.0), _player("C", "SG", 14.0)]
    metric_state = store.load()["ETR DK Points"]
    assert optimal["ETR DK Points"]["Lineup"] == expected_lineup
    assert metric_state["current_lineup"]["Lineup"] == expected_lineup
    assert cast(LineupResult, metric_state["last_notified_lineup"])["Lineup"] == expected_lineup
