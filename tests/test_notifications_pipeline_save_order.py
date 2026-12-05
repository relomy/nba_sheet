"""The order and conditions of the run's two state saves: Metric state, then Top-N state."""

from __future__ import annotations

from datetime import timedelta

import pytest

from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.types import EtrTopNAnalysis, NotificationStateByMetric, TopNStructureNotificationState
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    InMemoryNotificationStateStore,
    InMemoryTopNNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)
from tests.notifications_pipeline_helpers import _etr_optimal, _player, _seed_topn_state, _topn_analysis, run_pipeline

BASELINE = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta"], strong_pool=["Gamma"])
CORE_CHANGED = _topn_analysis(core_locks=["Alpha", "Delta"], must_haves=["Beta"], strong_pool=["Gamma"])
"""A Core change sends at once."""
MUST_CHANGED = _topn_analysis(core_locks=["Alpha"], must_haves=["Beta", "Delta"], strong_pool=["Gamma"])
"""A Must change waits for the next run to confirm it."""


class _RecordingMetricStore(InMemoryNotificationStateStore):
    def __init__(self, saves: list[str]) -> None:
        super().__init__()
        self._saves = saves

    def save(self, state: NotificationStateByMetric) -> None:
        self._saves.append(self._label(state))
        super().save(state)

    def _label(self, state: NotificationStateByMetric) -> str:
        return "metric"


class _PerMetricRecordingStore(_RecordingMetricStore):
    """Labels each save with its Metric: from empty state, each save adds the state of the Metric just processed."""

    def _label(self, state: NotificationStateByMetric) -> str:
        return next(reversed(state))


class _RecordingTopNStore(InMemoryTopNNotificationStateStore):
    def __init__(self, saves: list[str], state: TopNStructureNotificationState, *, fail: bool = False) -> None:
        super().__init__(state)
        self._saves = saves
        self._fail = fail

    def save(self, state: TopNStructureNotificationState) -> None:
        self._saves.append("topn")
        if self._fail:
            raise OSError("Top-N disk full")
        super().save(state)


def _run(
    saves: list[str],
    *,
    bot: RecordingSender | None = None,
    notify_etr: bool = True,
    analysis: EtrTopNAnalysis = CORE_CHANGED,
    fail_topn_save: bool = False,
    **overrides: bool,
) -> _RecordingTopNStore:
    """Run ``analysis`` against a seeded Top-N baseline, recording each save into ``saves``."""
    seeded = _seed_topn_state(BASELINE, alert_sent_at=FIXED_NOW - timedelta(hours=1)).load()
    topn_store = _RecordingTopNStore(saves, seeded, fail=fail_topn_save)
    run_pipeline(
        _etr_optimal([_player("A", "PG", 10.0)]),
        bot or RecordingSender(),
        notify_lineups={"ETR DK Points": notify_etr},
        state_store=_RecordingMetricStore(saves),
        topn_state_store=topn_store,
        etr_topn_analysis=analysis,
        topn=TopNNotificationSettings(exposure_move_threshold=5.0),
        **overrides,
    )
    return topn_store


@pytest.mark.parametrize("discord_components_v2", [True, False])
def test_metric_state_is_saved_before_top_n_state(discord_components_v2: bool) -> None:
    saves: list[str] = []
    bot = RecordingSender()

    _run(saves, bot=bot, discord_components_v2=discord_components_v2)

    # With cards, ETR carries Top-N in one message; without, Top-N goes alone after ETR.
    assert (len(bot.components), len(bot.messages)) == ((1, 0) if discord_components_v2 else (0, 2))
    assert saves == ["metric", "topn"]


def test_top_n_carried_by_etr_is_saved_after_etr_metric_state_and_before_the_other_metrics() -> None:
    saves: list[str] = []
    bot = RecordingSender()
    seeded = _seed_topn_state(BASELINE, alert_sent_at=FIXED_NOW - timedelta(hours=1)).load()
    optimal = {
        metric: opto(metric, [lineup_entry(metric, "A", "PG", 10.0)])
        for metric in ("ETR DK Points", "FL DK Points", "Averaged DK Points")
    }

    run_pipeline(
        optimal,
        bot,
        notify_lineups={},
        state_store=_PerMetricRecordingStore(saves),
        topn_state_store=_RecordingTopNStore(saves, seeded),
        etr_topn_analysis=CORE_CHANGED,
        topn=TopNNotificationSettings(exposure_move_threshold=5.0),
        discord_components_v2=True,
    )

    assert bot.messages == []  # Top-N went out in ETR's card, not alone
    assert saves == ["ETR DK Points", "topn", "FL DK Points", "Averaged DK Points"]


def test_failed_top_n_send_saves_no_top_n_state() -> None:
    saves: list[str] = []

    topn_store = _run(saves, bot=RecordingSender(fail_on_calls=(1,)), notify_etr=False)

    assert saves == ["metric"]
    assert (
        topn_store.load()["last_sent_topn_snapshot"]
        == _seed_topn_state(BASELINE, alert_sent_at=FIXED_NOW).load()["last_sent_topn_snapshot"]
    )


def test_top_n_send_decision_saves_no_top_n_state_when_notifications_are_off() -> None:
    saves: list[str] = []
    bot = RecordingSender()

    _run(saves, bot=bot, send_notifications=False)

    assert bot.messages == []
    assert saves == ["metric"]


def test_top_n_decision_that_does_not_send_is_saved_even_when_notifications_are_off() -> None:
    saves: list[str] = []

    topn_store = _run(saves, analysis=MUST_CHANGED, send_notifications=False)

    # The pending change is Top-N state the next run needs to confirm it.
    assert saves == ["metric", "topn"]
    assert topn_store.load()["pending_stabilization"]["run_count"] == 1


def test_top_n_save_error_propagates_after_metric_state_is_saved() -> None:
    saves: list[str] = []

    with pytest.raises(OSError, match="Top-N disk full"):
        _run(saves, fail_topn_save=True)

    assert saves == ["metric", "topn"]
