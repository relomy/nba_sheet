"""Whether each Metric's lineup notification sends this run, and what the run records for it."""

from __future__ import annotations

from dataclasses import dataclass

from nba_sheet.services.lineup_comparison_identity import lineups_have_same_players
from nba_sheet.services.lineup_notification_run import LineupNotificationRun
from nba_sheet.services.types import LineupResult, MetricNotificationState


@dataclass(frozen=True)
class MetricDecision:
    notify: bool
    reason: str
    set_pending_bootstrap: bool = False


_ZERO_DELTA_EPSILON = 1e-9


def _should_notify_metric(
    *,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool = False,
) -> MetricDecision:
    if not players_changed:
        if baseline_total is None and pending_bootstrap_notification and notifications_enabled:
            return MetricDecision(notify=True, reason="bootstrap")
        return MetricDecision(notify=False, reason="same_players")

    if baseline_total is None:
        if notifications_enabled:
            return MetricDecision(notify=True, reason="bootstrap")
        return MetricDecision(notify=False, reason="bootstrap_pending_disabled", set_pending_bootstrap=True)

    if not notifications_enabled:
        return MetricDecision(notify=False, reason="notifications_disabled")

    if abs(new_total - baseline_total) > threshold:
        return MetricDecision(notify=True, reason="threshold_exceeded")

    return MetricDecision(notify=False, reason="under_threshold")


def _resend_undelivered_or_decide(
    *,
    undelivered: bool,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool,
) -> MetricDecision:
    """An undelivered notification is re-sent whatever the players and threshold say."""
    if undelivered and notifications_enabled:
        return MetricDecision(notify=True, reason="undelivered")
    return _should_notify_metric(
        players_changed=players_changed,
        baseline_total=baseline_total,
        new_total=new_total,
        threshold=threshold,
        notifications_enabled=notifications_enabled,
        pending_bootstrap_notification=pending_bootstrap_notification,
    )


def _to_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def _metric_total(lineup: LineupResult | None, metric: str) -> float:
    if not lineup:
        return 0.0
    total_key = f"Total {metric}"
    if total_key in lineup:
        return _to_float(lineup.get(total_key))
    players = lineup.get("Lineup", [])
    total = 0.0
    for player in players:
        total += _to_float(player.get(metric))
    return total


def decide_metric(
    run: LineupNotificationRun, metric: str, metric_state: MetricNotificationState, new_lineup: LineupResult
) -> tuple[MetricDecision, float | None]:
    """Decide whether the Metric notifies; also returns the total change since its last notification."""
    old_players = metric_state["current_lineup"].get("Lineup", [])
    players_changed = not lineups_have_same_players(old_players, new_lineup.get("Lineup", []))
    baseline_lineup = metric_state["last_notified_lineup"]
    baseline_total = _metric_total(baseline_lineup, metric) if baseline_lineup else None
    new_total = _metric_total(new_lineup, metric)
    delta_total = (new_total - baseline_total) if baseline_total is not None else None
    decision = _resend_undelivered_or_decide(
        undelivered=metric_state["undelivered"],
        players_changed=players_changed,
        baseline_total=baseline_total,
        new_total=new_total,
        threshold=run.threshold,
        notifications_enabled=run.notifications_enabled(metric),
        pending_bootstrap_notification=metric_state["pending_bootstrap_notification"],
    )
    if players_changed and delta_total is not None:
        run.logger.info(
            "Lineup notification delta decision for %s: baseline=%.2f, new=%.2f, delta=%+.2f, "
            "threshold=%.2f, notify=%s, reason=%s.",
            metric,
            baseline_total,
            new_total,
            delta_total,
            run.threshold,
            decision.notify,
            decision.reason,
        )
    return decision, delta_total


def _debug_prefix(
    run: LineupNotificationRun, metric: str, decision: MetricDecision, delta_total: float | None
) -> str | None:
    """The prefix for a debug send of a nonzero change at or under the threshold, else ``None``."""
    if decision.reason != "under_threshold" or delta_total is None:
        return None
    if abs(delta_total) <= _ZERO_DELTA_EPSILON or not run.notifications_enabled(metric):
        return None
    run.logger.info(
        "Sending debug visibility lineup notification for %s: |delta|=%.2f <= threshold=%.2f.",
        metric,
        abs(delta_total),
        run.threshold,
    )
    return (
        "DEBUG: Sent despite delta threshold "
        f"(|delta|={abs(delta_total):.2f} <= threshold={run.threshold:.2f}); "
        "this would normally be suppressed."
    )


def resolve_send(
    run: LineupNotificationRun, metric: str, decision: MetricDecision, delta_total: float | None
) -> tuple[bool, str | None]:
    """Returns (send, notification_prefix)."""
    if decision.notify:
        if decision.reason == "threshold_exceeded" and delta_total is not None:
            run.logger.info(
                "Sending lineup notification for %s: |delta|=%.2f > threshold=%.2f.",
                metric,
                abs(delta_total),
                run.threshold,
            )
        return True, None

    prefix = _debug_prefix(run, metric, decision, delta_total)
    if prefix is not None:
        return True, prefix

    no_change_message = run.no_change_messages.get(metric)
    if no_change_message and run.notify_lineups[metric] and decision.reason == "same_players":
        run.logger.info(no_change_message)
    return False, None


def record_run(metric_state: MetricNotificationState, new_lineup: LineupResult, decision: MetricDecision) -> None:
    """Every run moves the Metric's current Opto forward, sent or not.

    A pending bootstrap is cleared only once its message is delivered (``notification_delivery.send_notification``).
    """
    metric_state["current_lineup"] = new_lineup
    if decision.set_pending_bootstrap:
        metric_state["pending_bootstrap_notification"] = True
