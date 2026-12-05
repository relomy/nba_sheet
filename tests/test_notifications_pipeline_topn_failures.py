from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

import pytest

from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore
from nba_sheet.services.topn_structure_notification_state import JsonFileTopNNotificationStateStore
from nba_sheet.services.topn_structure_notifications import build_topn_structure_snapshot
from nba_sheet.services.types import EtrTopNAnalysis, TopNStructureNotificationState
from tests.lineup_notification_helpers import (
    InMemoryNotificationStateStore,
    RecordingSender,
)
from tests.notifications_pipeline_helpers import (
    _etr_optimal,
    _player,
    _seed_topn_state,
    _topn_analysis,
    run_pipeline,
)


class _UntouchableTopNStore:
    """A ``TopNNotificationStateStore`` that fails the test if the run reads or writes Top-N state."""

    def load(self) -> TopNStructureNotificationState:
        raise AssertionError("Top-N state should not be read")

    def save(self, state: TopNStructureNotificationState) -> None:
        raise AssertionError("Top-N state should not be saved")


def test_topn_notifications_missing_analysis_suppresses_without_crashing(caplog) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    caplog.set_level(logging.INFO)

    run_pipeline(
        _etr_optimal([_player("A", "PG", 10.0)]),
        bot,
        notify_lineups={"ETR DK Points": False},
        state_store=store,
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
    caplog, payload, expected_fragment
) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    caplog.set_level(logging.INFO)

    # The decision engine needs the saved Top-N state, so an unread store shows it was not invoked.
    run_pipeline(
        _etr_optimal([_player("A", "PG", 10.0)]),
        bot,
        notify_lineups={"ETR DK Points": False},
        state_store=store,
        topn_state_store=_UntouchableTopNStore(),
        etr_topn_analysis=cast(EtrTopNAnalysis, payload),
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    assert bot.messages == []
    assert expected_fragment in caplog.text
    assert "Top-N structure notification decision: action=suppress reasons=invalid_topn_analysis" in caplog.text


def test_topn_notifications_payload_missing_unused_fields_still_reaches_decision_engine(caplog) -> None:
    bot = RecordingSender()
    store = InMemoryNotificationStateStore()
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    topn_store = _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc))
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
    caplog.set_level(logging.INFO)

    run_pipeline(
        _etr_optimal([_player("A", "PG", 10.0)]),
        bot,
        notify_lineups={"ETR DK Points": False},
        state_store=store,
        topn_state_store=topn_store,
        etr_topn_analysis=payload,
        topn_structure_notification_enabled=True,
        topn_structure_notification_cooldown_minutes=15,
        topn_structure_exposure_move_threshold=5.0,
        topn_structure_stabilization_runs=2,
    )

    assert "invalid_topn_analysis" not in caplog.text
    assert "Top-N structure notification decision: action=send reasons=core_changed" in caplog.text
    assert len(bot.messages) == 1
    assert topn_store.load()["last_sent_topn_snapshot"] == build_topn_structure_snapshot(payload)


def test_metric_state_is_persisted_when_topn_send_fails() -> None:
    bot = RecordingSender(fail_on_calls=(2,))
    store = InMemoryNotificationStateStore()
    baseline_topn = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
    topn_store = _seed_topn_state(
        baseline_topn,
        alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc),
    )
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])

    run_pipeline(
        _etr_optimal([_player("A", "PG", 10.0)]),
        bot,
        notify_lineups={"ETR DK Points": True},
        state_store=store,
        topn_state_store=topn_store,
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
    topn_store = JsonFileTopNNotificationStateStore(topn_path)
    topn_store.save(
        _seed_topn_state(baseline_topn, alert_sent_at=datetime(2026, 3, 30, 9, 0, tzinfo=timezone.utc)).load()
    )
    previous_topn = topn_store.load()
    current_topn = _topn_analysis(core_locks=["Alpha", "Delta"])

    def run() -> None:
        run_pipeline(
            optimal,
            bot,
            notify_lineups={"ETR DK Points": True},
            state_store=JsonFileNotificationStateStore(lineup_path),
            topn_state_store=JsonFileTopNNotificationStateStore(topn_path),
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
    assert topn_store.load() == previous_topn
    assert ([len(cards) for cards in bot.components], len(bot.messages)) == (card_sizes, text_count)
    expected_retry_cards = [cards[-1:] for cards in bot.components]
    expected_retry_text = bot.messages[-1:]
    card_count = len(bot.components)

    # New store instances in run() reload the delivered ETR baseline and the unchanged Top-N state from disk.
    run()

    assert (bot.components[card_count:], bot.messages[text_count:]) == (expected_retry_cards, expected_retry_text)
    assert topn_store.load()["last_sent_topn_snapshot"] == build_topn_structure_snapshot(current_topn)
