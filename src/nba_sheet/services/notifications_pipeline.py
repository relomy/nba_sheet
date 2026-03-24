from __future__ import annotations

import logging
from datetime import datetime

from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_comparison_handler import (
    generate_compact_change_notifications,
    lineups_effectively_same,
)
from nba_sheet.services.lineup_handler import process_lineups
from nba_sheet.services.types import LineupChange, NotifyLineups, OptimalLineups, ProjectionTable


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
) -> None:
    """Handle lineup changes and send notifications."""
    logger = logging.getLogger(__name__)
    if not optimal_lineups:
        logger.warning("No optimal lineups generated; skipping lineup processing.")
        return

    persist_metrics = {
        metric for metric in optimal_lineups if send_notifications and notify_lineups.get(metric, True)
    }
    changes = process_lineups(optimal_lineups, persist_metrics=persist_metrics)
    changes_by_metric: dict[str, list[LineupChange]] = {
        "ETR DK Points": [c for c in changes if c["metric"] == "ETR DK Points"],
        "FL DK Points": [c for c in changes if c["metric"] == "FL DK Points"],
        "Averaged DK Points": [c for c in changes if c["metric"] == "Averaged DK Points"],
    }

    _dispatch_metric_notifications(
        metric="ETR DK Points",
        metric_changes=changes_by_metric["ETR DK Points"],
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
        no_change_message=(
            "No changes detected in the optimized lineups for ETR DK Points." if etr_data_available else None
        ),
    )

    _dispatch_metric_notifications(
        metric="FL DK Points",
        metric_changes=changes_by_metric["FL DK Points"],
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

    averaged_changes = changes_by_metric["Averaged DK Points"]
    if averaged_changes:
        same_as_etr = False
        etr_lineup = optimal_lineups.get("ETR DK Points", {}).get("Lineup", [])
        averaged_lineup = optimal_lineups.get("Averaged DK Points", {}).get("Lineup", [])
        if etr_lineup and averaged_lineup:
            same_as_etr = lineups_effectively_same(etr_lineup, averaged_lineup)
        for change in averaged_changes:
            change["same_as_etr"] = same_as_etr

    _dispatch_metric_notifications(
        metric="Averaged DK Points",
        metric_changes=averaged_changes,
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
        no_change_message=(
            "No changes detected in the optimized lineups for Averaged DK Points." if combined_dict else None
        ),
    )
