from __future__ import annotations

from contextlib import nullcontext
from datetime import UTC, datetime
from functools import partial
from typing import Any, cast

from nba_sheet import clock, config
from nba_sheet.services.etr_cooldown import CooldownDecision
from nba_sheet.services.etr_next_contact import NextContact
from nba_sheet.services.etr_outcome import Delivered, EtrUpdate, Failed
from nba_sheet.services.etr_status import EtrStatus
from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.opto_comparison import compare_optos
from nba_sheet.services.pipeline_types import RunConfig, Services, UpdateCheck
from nba_sheet.services.providers.models import ProviderFetchResult
from nba_sheet.services.types import LineupChange, LineupResult
from tests.clock_lock import FIXED_NOW


def lineup_change(change: dict[str, Any]) -> LineupChange:
    """A change from an ad-hoc renderer payload: the old and new Opto players, compared by ``compare_optos``.

    The payload's ``added`` and ``removed`` are the expected Swaps in and out, kept as readable expectations;
    they must match the comparison's. An empty ``old_lineup`` means there is no baseline Opto.
    """
    payload = dict(change)
    added, removed = payload.pop("added"), payload.pop("removed")
    old_players, new_players = payload.pop("old_lineup"), payload.pop("new_lineup")
    baseline = cast(LineupResult, {"Lineup": old_players}) if old_players else None
    comparison = compare_optos(payload["metric"], baseline, {"Lineup": new_players})
    assert (comparison.swaps_in, comparison.swaps_out) == (added, removed), "payload Swaps disagree with compare_optos"
    return cast(LineupChange, {**payload, "comparison": comparison})


def run_config(**overrides: Any) -> RunConfig:
    """A RunConfig with neutral defaults; override only what a test reads."""
    values: dict[str, Any] = {
        "notification_settings": NotificationSettings(send_notifications=False, notify_lineups={}),
        "top_lineups_count": 5,
        "must_have_min_appearances": 4,
        "min_lineup_diff": 2,
        "last_updated_etr": FIXED_NOW,
        "last_updated_flabs": FIXED_NOW,
        "required_players": [],
        "ignored_players": [],
        "constraint_conflicts": [],
        "required_players_signature": "",
        "ignored_players_signature": "",
        "constraints_changed": False,
        "force_update": False,
    }
    return RunConfig(**{**values, **overrides})


class NullCooldown:
    """An ETR cooldown that records nothing, for tests that do not exercise it."""

    def contact_lock(self, *, wait_seconds=0):
        return nullcontext()

    def independent_contact_hold(self) -> None:
        return None

    def next_contact(self) -> NextContact:
        return NextContact(CooldownDecision(True), None, False)

    def record_success(self) -> bool:
        return True

    def record_browser_delivery(self) -> bool:
        return True

    def record_failure(self, _category: str) -> bool:
        return True

    def release_pre_tip(self) -> bool:
        return True

    def alert_view(self) -> None:
        return None


def services(**overrides: Any) -> Services:
    """Services with placeholder objects; override only what a test uses."""
    values: dict[str, Any] = {
        "sheet": None,
        "bot": None,
        "flabs_service": None,
        "flabs_disabled": False,
        "etr_service": None,
        "etr_cooldown": NullCooldown(),
        "etr_decision": CooldownDecision(True),
        "etr_status": EtrStatus(config.etr_status_path(), partial(clock.now, UTC)),
    }
    return Services(**{**values, **overrides})


def update_check(**overrides: Any) -> UpdateCheck:
    """An UpdateCheck with neutral defaults; override only what a test reads."""
    values: dict[str, Any] = {
        "flabs_created_dt": None,
        "flabs_changed": False,
        "last_updated_on_etr": datetime(2026, 2, 8, 18, 0, tzinfo=UTC),
        "etr_updated_at_is_fallback": False,
        "etr_changed": False,
        "etr_projections": None,
        "metadata": {},
    }
    return UpdateCheck(**{**values, **overrides})


def delivered_update(changed: bool, updated_at: datetime | None) -> EtrUpdate:
    """An EtrUpdate whose requests fetch delivered (empty) projections."""
    outcome = Delivered(via="requests", projections=ProviderFetchResult(records={}))
    return EtrUpdate(changed=changed, updated_at=updated_at, updated_at_is_fallback=False, outcome=outcome)


def failed_update(updated_at: datetime | None) -> EtrUpdate:
    """An EtrUpdate whose fetch failed: nothing changed, the previous time is kept."""
    return EtrUpdate(changed=False, updated_at=updated_at, updated_at_is_fallback=False, outcome=Failed("error"))
