"""The config settings a Lineup notification run reads, each default stated once.

``config.py`` resolves each setting from env, config file and these defaults, then packs them into
one ``NotificationSettings`` that setup, the pipeline and the run pass along unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from nba_sheet.services.metrics import default_notify_lineups
from nba_sheet.services.types import NotifyLineups


@dataclass(frozen=True)
class TopNNotificationSettings:
    """When a Top-N structure update sends and how it renders: the ``topn_structure_*`` config keys."""

    enabled: bool = True
    cooldown_minutes: int = 15
    exposure_move_threshold: float = 20.0
    stabilization_runs: int = 2
    movers_count: int = 5
    movers_hard_cap: int = 7
    tier_max_names: int = 8


@dataclass(frozen=True)
class NotificationSettings:
    """Whether and how a Lineup notification run sends; each field but ``topn`` is its config key."""

    send_notifications: bool = True
    notify_lineups: NotifyLineups = field(default_factory=default_notify_lineups)
    lineup_notification_delta_threshold: float = 0.0
    discord_components_v2: bool = True
    dashboard_url: str = ""
    lineup_check_notification_enabled: bool = True
    topn: TopNNotificationSettings = field(default_factory=TopNNotificationSettings)


DEFAULT_NOTIFICATION_SETTINGS = NotificationSettings()
