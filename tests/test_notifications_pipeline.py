from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import notifications_pipeline
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import EtrTopNAnalysis, LineupEntry, LineupResult, OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)


def _player(name: str, position: str, points: float, salary: int = 5000) -> LineupEntry:
    entry = lineup_entry("ETR DK Points", name, position, points, salary=salary)
    entry["Tipoff (ET)"] = "2026-03-22 19:30"
    return entry


def _etr_optimal(lineup: list[LineupEntry]) -> OptimalLineups:
    return {"ETR DK Points": opto("ETR DK Points", lineup, total_salary=49800, total_points=266.9)}


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def _topn_analysis(
    *,
    core_locks: list[str] | None = None,
    must_haves: list[str] | None = None,
    strong_pool: list[str] | None = None,
    exposures: list[dict[str, object]] | None = None,
    requested_count: int = 5,
    found_count: int = 5,
) -> EtrTopNAnalysis:
    return cast(
        EtrTopNAnalysis,
        {
            "requested_count": requested_count,
            "found_count": found_count,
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


def _seed_topn_state(
    snapshot: EtrTopNAnalysis, *, alert_sent_at: datetime, cooldown_until: datetime | None = None
) -> None:
    state = topn_state.default_notification_state()
    state["last_sent_topn_snapshot"] = snapshot
    state["last_topn_alert_sent_at"] = alert_sent_at
    if cooldown_until is not None:
        state["deferred_cooldown"] = {
            "snapshot": snapshot,
            "until": cooldown_until,
        }
    topn_state.save_notification_state(state)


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


def test_topn_notifications_missing_analysis_suppresses_without_crashing(caplog) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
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
        etr_topn_analysis=None,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    assert bot.messages == []
    assert "invalid_topn_analysis" in caplog.text


@pytest.mark.parametrize(
    ("payload", "expected_fragment"),
    [
        (
            {
                "found_count": 5,
                "min_lineup_diff": 2,
            },
            "invalid_topn_analysis",
        ),
        (
            {
                "requested_count": 0,
                "found_count": 5,
                "min_lineup_diff": 2,
            },
            "invalid_topn_analysis",
        ),
        (
            {
                "requested_count": 5,
                "found_count": -1,
                "min_lineup_diff": 2,
            },
            "invalid_topn_analysis",
        ),
        (
            {
                "requested_count": 5,
                "found_count": 5,
                "min_lineup_diff": -1,
            },
            "invalid_topn_analysis",
        ),
    ],
)
def test_topn_notifications_malformed_dict_suppresses_without_invoking_decision_engine(
    monkeypatch, caplog, payload, expected_fragment
) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))

    def _boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("decision engine should not be called for malformed payloads")

    monkeypatch.setattr(notifications_pipeline, "decide_topn_structure_notification", _boom)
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
        etr_topn_analysis=cast(EtrTopNAnalysis, payload),
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    saved = topn_state.load_notification_state()
    assert bot.messages == []
    assert expected_fragment in caplog.text
    assert saved["last_sent_topn_snapshot"] == build_topn_structure_snapshot(baseline_topn)


def test_topn_notifications_payload_missing_unused_fields_still_reaches_decision_engine(monkeypatch, caplog) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
    payload = cast(
        EtrTopNAnalysis,
        {
            "requested_count": 5,
            "found_count": 5,
            "min_lineup_diff": 2,
            "core_locks": ["Alpha", "Delta"],
            "must_haves": ["Beta"],
            "strong_pool": ["Gamma"],
            "exposures": [
                {
                    "name": "Alpha",
                    "exposure_pct": 75.0,
                }
            ],
            "ranked_lineups": "bad",
        },
    )
    calls: list[EtrTopNAnalysis] = []

    def _fake_decide(
        etr_topn_analysis: EtrTopNAnalysis,
        state,
        **kwargs: object,
    ) -> dict[str, object]:
        calls.append(etr_topn_analysis)
        return {
            "action": "suppress",
            "reasons": ["no_significant_change"],
            "message": None,
            "next_state": state,
            "snapshot": payload,
            "diff": {
                "core_added": [],
                "core_removed": [],
                "must_have_added": [],
                "must_have_removed": [],
                "strong_pool_added": [],
                "strong_pool_removed": [],
                "feasibility_toggled": False,
                "feasibility_from": True,
                "feasibility_to": True,
                "exposure_movers": [],
            },
        }

    monkeypatch.setattr(notifications_pipeline, "decide_topn_structure_notification", _fake_decide)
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
        etr_topn_analysis=payload,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    assert calls == [payload]
    assert "invalid_topn_analysis" not in caplog.text
    assert bot.messages == []


def test_metric_state_is_persisted_when_topn_send_fails() -> None:
    bot = RecordingSender(fail_on_calls=(2,))
    store = InMemoryNotificationStateStore()
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    _seed_topn_state(
        baseline_topn,
        alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc),
    )
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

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
        notify_lineups={"ETR DK Points": True},
        send_notifications=True,
        state_store=store,
        clock=FixedClock(),
        etr_topn_analysis=current_topn,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    metric_state = store.load()["ETR DK Points"]
    assert metric_state["last_notified_lineup"] is not None
    assert metric_state["pending_bootstrap_notification"] is False
    assert metric_state["undelivered"] is False


@pytest.mark.parametrize(("discord_components_v2", "card_sizes", "text_count"), [(True, [2], 0), (False, [], 2)])
def test_topn_save_failure_preserves_delivered_etr_without_resending(
    tmp_path, monkeypatch, caplog, discord_components_v2, card_sizes, text_count
) -> None:
    bot = RecordingSender()
    lineup_path = tmp_path / "lineups.json"
    topn_path = tmp_path / "topn_notification_state.json"
    optimal = _etr_optimal([_player("A", "PG", 10.0)])
    baseline_topn = _topn_analysis(core_locks=["Alpha"])
    _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
    previous_topn = topn_state.load_notification_state()
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"])

    def run() -> None:
        handle_notifications_and_changes(
            optimal,
            cast(WebhookSender, bot),
            required_players=[],
            ignored_players=[],
            constraint_conflicts=[],
            etr_data_available=True,
            combined_dict={},
            etr_dict={},
            flabs_dict={},
            combined_all_dict={},
            notify_lineups={"ETR DK Points": True},
            send_notifications=True,
            state_store=JsonFileNotificationStateStore(lineup_path),
            clock=FixedClock(),
            etr_topn_analysis=current_topn,
            discord_components_v2=discord_components_v2,
        )

    replace = os.replace

    def fail_topn_replace(src, dst) -> None:
        if Path(dst) == topn_path:
            raise OSError("Top-N replace failed")
        replace(src, dst)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", fail_topn_replace)
        with pytest.raises(OSError, match="Top-N replace failed"):
            run()

    assert "Failed to save Top-N notification state: Top-N replace failed" in caplog.text
    saved = JsonFileNotificationStateStore(lineup_path).load()["ETR DK Points"]
    assert saved == {
        "current_lineup": optimal["ETR DK Points"],
        "last_notified_lineup": optimal["ETR DK Points"],
        "last_notified_projections": {},
        "pending_bootstrap_notification": False,
        "undelivered": False,
        "undelivered_debug_note": None,
    }
    assert topn_state.load_notification_state() == previous_topn
    assert ([len(cards) for cards in bot.components], len(bot.messages)) == (card_sizes, text_count)
    expected_retry_cards = [cards[-1:] for cards in bot.components]
    expected_retry_text = bot.messages[-1:]
    card_count = len(bot.components)

    # A new store instance in run() reloads the delivered ETR baseline from disk.
    run()

    assert (bot.components[card_count:], bot.messages[text_count:]) == (expected_retry_cards, expected_retry_text)
    assert topn_state.load_notification_state()["last_sent_topn_snapshot"] == build_topn_structure_snapshot(
        current_topn
    )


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
