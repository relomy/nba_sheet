from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast

from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.types import LineupChange


def lineup_change(change: dict[str, Any]) -> LineupChange:
    """Cast helper for ad-hoc change payloads used in tests."""
    return cast(LineupChange, change)


def minimal_setup_data(
    *,
    sheet: object,
    ignored_players: list[str] | None = None,
    required_players: list[str] | None = None,
) -> SetupData:
    """Return a minimal SetupData payload for tests that only read constraints."""
    return cast(
        SetupData,
        {
            "sheet": sheet,
            "ignored_players": ignored_players or [],
            "required_players": required_players or [],
            "config": {},
            "bot": None,
            "notification_settings": NotificationSettings(send_notifications=False, notify_lineups={}),
            "last_updated_etr": datetime.now(timezone.utc),
            "last_updated_flabs": datetime.now(timezone.utc),
            "constraint_conflicts": [],
            "required_players_signature": "",
            "ignored_players_signature": "",
            "constraints_changed": False,
            "flabs_service": None,
            "etr_service": None,
            "force_update": False,
        },
    )
