from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_comparison_handler import (
    generate_compact_change_notifications,
    lineups_effectively_same,
)
from nba_sheet.services.lineup_comparison_identity import lineups_have_same_players
from nba_sheet.services.lineup_handler import (
    compare_lineups,
    extract_current_lineups,
    inject_deltas,
    load_notification_state,
    save_notification_state,
)
from nba_sheet.services.types import LineupChange, LineupResult, NotifyLineups, OptimalLineups, ProjectionTable


@dataclass(frozen=True)
class MetricDecision:
    notify: bool
    reason: str
    set_pending_bootstrap: bool = False
    clear_pending_bootstrap: bool = False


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
            return MetricDecision(notify=True, reason="bootstrap", clear_pending_bootstrap=True)
        return MetricDecision(notify=False, reason="same_players")

    if baseline_total is None:
        if notifications_enabled:
            return MetricDecision(notify=True, reason="bootstrap", clear_pending_bootstrap=True)
        return MetricDecision(notify=False, reason="bootstrap_pending_disabled", set_pending_bootstrap=True)

    if not notifications_enabled:
        return MetricDecision(notify=False, reason="notifications_disabled")

    if abs(new_total - baseline_total) > threshold:
        return MetricDecision(notify=True, reason="threshold_exceeded")

    return MetricDecision(notify=False, reason="under_threshold")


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


def _dispatch_metric_notifications(
    metric: str,
    metric_changes: list[LineupChange],
    notify_lineups: NotifyLineups,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    flabs_status: str,
    bot: WebhookSender,
    send_notifications: bool,
    logger: logging.Logger,
    no_change_message: str | None = None,
) -> None:
    if metric_changes:
        if notify_lineups.get(metric, True):
            notifications = generate_compact_change_notifications(
                metric_changes,
                required_players=required_players,
                ignored_players=ignored_players,
                constraint_conflicts=constraint_conflicts,
                etr_last_updated=etr_last_updated,
                flabs_last_updated=flabs_last_updated,
                flabs_status=flabs_status,
            )
            for notification in notifications:
                logger.info(notification)
                if send_notifications:
                    bot.send_message(notification)
                else:
                    logger.info("Notifications disabled; would send %s lineup update.", metric)
        return
    if no_change_message and notify_lineups.get(metric, True):
        logger.info(no_change_message)


def handle_notifications_and_changes(
    optimal_lineups: OptimalLineups,
    bot: WebhookSender,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_data_available: bool,
    combined_dict: ProjectionTable,
    notify_lineups: NotifyLineups,
    send_notifications: bool = False,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
    flabs_status: str = "available",
    lineup_notification_delta_threshold: float = 0.0,
) -> None:
    """Handle lineup changes and send notifications."""
    logger = logging.getLogger(__name__)
    if not optimal_lineups:
        logger.warning("No optimal lineups generated; skipping lineup processing.")
        return

    state = load_notification_state()
    current_lineups = extract_current_lineups(state)
    inject_deltas(optimal_lineups)
    detected_changes = compare_lineups(current_lineups, optimal_lineups)
    changes_by_metric: dict[str, LineupChange] = {change["metric"]: change for change in detected_changes}

    no_change_messages: dict[str, str] = {}
    if etr_data_available:
        no_change_messages["ETR DK Points"] = "No changes detected in the optimized lineups for ETR DK Points."
    if combined_dict:
        no_change_messages["Averaged DK Points"] = (
            "No changes detected in the optimized lineups for Averaged DK Points."
        )

    for metric, new_lineup in optimal_lineups.items():
        metric_state = state.get(
            metric,
            {
                "current_lineup": {},
                "last_notified_lineup": None,
                "pending_bootstrap_notification": False,
            },
        )
        state[metric] = metric_state
        current_lineup = metric_state.get("current_lineup", {})
        old_players = current_lineup.get("Lineup", [])
        new_players = new_lineup.get("Lineup", [])

        players_changed = not lineups_have_same_players(old_players, new_players)
        notifications_enabled = bool(send_notifications and notify_lineups.get(metric, True))
        baseline_lineup = metric_state.get("last_notified_lineup")
        decision = _should_notify_metric(
            players_changed=players_changed,
            baseline_total=_metric_total(baseline_lineup, metric) if baseline_lineup else None,
            new_total=_metric_total(new_lineup, metric),
            threshold=lineup_notification_delta_threshold,
            notifications_enabled=notifications_enabled,
            pending_bootstrap_notification=bool(metric_state.get("pending_bootstrap_notification", False)),
        )

        metric_state["current_lineup"] = new_lineup
        if decision.set_pending_bootstrap:
            metric_state["pending_bootstrap_notification"] = True
        if decision.clear_pending_bootstrap:
            metric_state["pending_bootstrap_notification"] = False

        if not decision.notify:
            message = no_change_messages.get(metric)
            if message and notify_lineups.get(metric, True) and decision.reason == "same_players":
                logger.info(message)
            continue

        metric_change = changes_by_metric.get(metric)
        if metric_change is None:
            metric_change = {
                "metric": metric,
                "added": [],
                "removed": [],
                "new_lineup": new_players,
                "old_lineup": old_players,
            }
        metric_changes: list[LineupChange] = [cast(LineupChange, metric_change)]

        if metric == "Averaged DK Points":
            same_as_etr = False
            etr_lineup = optimal_lineups.get("ETR DK Points", {}).get("Lineup", [])
            if etr_lineup and new_players:
                same_as_etr = lineups_effectively_same(etr_lineup, new_players)
            for change in metric_changes:
                change["same_as_etr"] = same_as_etr

        _dispatch_metric_notifications(
            metric=metric,
            metric_changes=metric_changes,
            notify_lineups=notify_lineups,
            required_players=required_players,
            ignored_players=ignored_players,
            constraint_conflicts=constraint_conflicts,
            etr_last_updated=etr_last_updated,
            flabs_last_updated=flabs_last_updated,
            flabs_status=flabs_status,
            bot=bot,
            send_notifications=send_notifications,
            logger=logger,
        )
        metric_state["last_notified_lineup"] = new_lineup
        metric_state["pending_bootstrap_notification"] = False

    save_notification_state(state)
