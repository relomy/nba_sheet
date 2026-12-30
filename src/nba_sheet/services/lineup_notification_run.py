"""The values one lineup notification run shares across its Metric decisions and sends."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_change_notifications import LineupNotification, render_lineup_notification
from nba_sheet.services.types import LineupChange, NotifyLineups, OptimalLineups


@dataclass(frozen=True)
class TopNUpdate:
    """A Top-N update this run sends, decided before the Metrics send."""

    message: str
    container: dict


@dataclass(frozen=True)
class LineupNotificationRun:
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
    dashboard_url: str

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
            dashboard_url=self.dashboard_url,
            debug_note=debug_note,
        )
