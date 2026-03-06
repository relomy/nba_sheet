from nba_sheet.services.lineup_comparison_identity import lineups_have_same_players
from nba_sheet.services.notifications_pipeline import _should_notify_metric


def test_same_players_empty_vs_empty_is_same() -> None:
    assert lineups_have_same_players([], []) is True


def test_same_players_different_scores_suppresses_notification() -> None:
    decision = _should_notify_metric(
        players_changed=False,
        baseline_total=100.0,
        new_total=100.6,
        threshold=0.5,
        notifications_enabled=True,
    )
    assert decision.notify is False
    assert decision.reason == "same_players"


def test_missing_baseline_and_notifications_enabled_bootstraps_without_threshold() -> None:
    decision = _should_notify_metric(
        players_changed=True,
        baseline_total=None,
        new_total=100.0,
        threshold=0.5,
        notifications_enabled=True,
    )
    assert decision.notify is True
    assert decision.reason == "bootstrap"
    assert decision.clear_pending_bootstrap is True


def test_exact_threshold_delta_suppresses() -> None:
    decision = _should_notify_metric(
        players_changed=True,
        baseline_total=100.0,
        new_total=100.5,
        threshold=0.5,
        notifications_enabled=True,
    )
    assert decision.notify is False
    assert decision.reason == "under_threshold"
