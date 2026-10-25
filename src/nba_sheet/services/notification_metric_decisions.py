from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_change_notifications import LineupNotification, render_lineup_notification
from nba_sheet.services.lineup_comparison_identity import lineups_effectively_same, lineups_have_same_players
from nba_sheet.services.lineup_handler import compare_lineups
from nba_sheet.services.metrics import ETR
from nba_sheet.services.types import (
    LineupChange,
    LineupResult,
    MetricNotificationState,
    NotifyLineups,
    OptimalLineups,
)


@dataclass(frozen=True)
class _MetricDecision:
    notify: bool
    reason: str
    set_pending_bootstrap: bool = False


_ZERO_DELTA_EPSILON = 1e-9


@dataclass(frozen=True)
class _TopNUpdate:
    """A Top-N update this run sends, decided before the Metrics send."""

    message: str
    container: dict


@dataclass(frozen=True)
class _Run:
    """This run's inputs that every Metric's lineup notification shares."""

    optimal_lineups: OptimalLineups
    notify_lineups: NotifyLineups
    send_notifications: bool
    threshold: float
    no_change_messages: dict[str, str]
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    etr_last_updated: datetime | None
    flabs_last_updated: datetime | None
    flabs_status: str
    now: datetime
    bot: WebhookSender
    logger: logging.Logger
    discord_components_v2: bool
    sheet_url: str

    def notifications_enabled(self, metric: str) -> bool:
        return bool(self.send_notifications and self.notify_lineups[metric])

    def render(self, change: LineupChange, debug_note: str | None) -> LineupNotification:
        return render_lineup_notification(
            change,
            required_players=self.required_players,
            ignored_players=self.ignored_players,
            constraint_conflicts=self.constraint_conflicts,
            etr_last_updated=self.etr_last_updated,
            flabs_last_updated=self.flabs_last_updated,
            flabs_status=self.flabs_status,
            now=self.now,
            sheet_url=self.sheet_url,
            debug_note=debug_note,
        )


def _should_notify_metric(
    *,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool = False,
) -> _MetricDecision:
    if not players_changed:
        if baseline_total is None and pending_bootstrap_notification and notifications_enabled:
            return _MetricDecision(notify=True, reason="bootstrap")
        return _MetricDecision(notify=False, reason="same_players")

    if baseline_total is None:
        if notifications_enabled:
            return _MetricDecision(notify=True, reason="bootstrap")
        return _MetricDecision(notify=False, reason="bootstrap_pending_disabled", set_pending_bootstrap=True)

    if not notifications_enabled:
        return _MetricDecision(notify=False, reason="notifications_disabled")

    if abs(new_total - baseline_total) > threshold:
        return _MetricDecision(notify=True, reason="threshold_exceeded")

    return _MetricDecision(notify=False, reason="under_threshold")


def _resend_undelivered_or_decide(
    *,
    undelivered: bool,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool,
) -> _MetricDecision:
    """An undelivered notification is re-sent whatever the players and threshold say."""
    if undelivered and notifications_enabled:
        return _MetricDecision(notify=True, reason="undelivered")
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


def _rendered_baseline_lineup(metric_state: MetricNotificationState) -> LineupResult | None:
    """A Metric's baseline Opto for the rendered total change and added/removed.

    That is its last notified Opto. Before its first notification there is none, so a bootstrap
    message compares against the previous run's Opto instead.
    """
    return metric_state["last_notified_lineup"] or metric_state["current_lineup"] or None


def _lineup_change(metric: str, baseline_lineup: LineupResult | None, new_lineup: LineupResult) -> LineupChange:
    """The players added and removed since the Metric's rendered baseline Opto."""
    detected = compare_lineups({metric: baseline_lineup} if baseline_lineup else {}, {metric: new_lineup})
    if detected:
        return detected[0]
    return {
        "metric": metric,
        "added": [],
        "removed": [],
        "new_lineup": new_lineup.get("Lineup", []),
        "old_lineup": (baseline_lineup or {}).get("Lineup", []),
    }


def _same_as_etr(optimal_lineups: OptimalLineups, new_lineup: LineupResult) -> bool:
    etr_players = optimal_lineups.get(ETR.key, {}).get("Lineup", [])
    new_players = new_lineup.get("Lineup", [])
    if not etr_players or not new_players:
        return False
    return lineups_effectively_same(etr_players, new_players)


def _decide_metric(
    run: _Run, metric: str, metric_state: MetricNotificationState, new_lineup: LineupResult
) -> tuple[_MetricDecision, float | None]:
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


def _debug_prefix(run: _Run, metric: str, decision: _MetricDecision, delta_total: float | None) -> str | None:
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


def _resolve_send(
    run: _Run, metric: str, decision: _MetricDecision, delta_total: float | None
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


def _record_run(metric_state: MetricNotificationState, new_lineup: LineupResult, decision: _MetricDecision) -> None:
    """Every run moves the Metric's current Opto forward, sent or not.

    A pending bootstrap is cleared only once its message is delivered (``_send_notification``).
    """
    metric_state["current_lineup"] = new_lineup
    if decision.set_pending_bootstrap:
        metric_state["pending_bootstrap_notification"] = True
