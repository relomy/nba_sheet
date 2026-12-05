from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, cast

from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.opto_comparison import compare_optos
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.types import LineupChange, LineupResult


def lineup_change(change: dict[str, Any]) -> LineupChange:
    """A change from an ad-hoc renderer payload: the old and new Opto players, compared by ``compare_optos``.

    The payload's ``added`` and ``removed`` are the expected Swaps in and out, kept as readable expectations;
    they must match the comparison's. An empty ``old_lineup`` means there is no baseline Opto.
    """
    payload = dict(change)
    added, removed = payload.pop("added"), payload.pop("removed")
    old_players, new_players = payload.pop("old_lineup"), payload.pop("new_lineup")
    baseline = cast(LineupResult, {"Lineup": old_players}) if old_players else None
    comparison = compare_optos(payload["metric"], baseline, cast(LineupResult, {"Lineup": new_players}))
    assert (comparison.swaps_in, comparison.swaps_out) == (added, removed), "payload Swaps disagree with compare_optos"
    return cast(LineupChange, {**payload, "comparison": comparison})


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
