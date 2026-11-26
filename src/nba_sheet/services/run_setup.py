from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, cast

import requests
from dfs_common.discord import WebhookSender

from nba_sheet import config as app_config
from nba_sheet.services.file_handler import read_last_updated
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.implementations.flabs_service import FlabsService
from nba_sheet.services.metrics import default_notify_lineups
from nba_sheet.services.pipeline_types import ConstraintState, SetupData
from nba_sheet.services.providers.etr_provider import EtrProvider
from nba_sheet.services.providers.flabs_provider import FlabsProvider
from nba_sheet.services.providers.models import ProviderUpdate
from nba_sheet.services.sheets_service import build_dfs_sheet_service
from nba_sheet.services.types import Config

LAST_UPDATED_FILE = str(app_config.last_updated_path())


def load_config() -> Config:
    return app_config.load_config()


def _players_signature(players: list[str]) -> str:
    normalized = sorted({name.strip() for name in players if name and name.strip()})
    return "|".join(normalized)


def resolve_player_constraint_conflicts(
    required_players: list[str], ignored_players: list[str]
) -> tuple[list[str], list[str], list[str]]:
    ignored_set = {name for name in ignored_players if name}
    conflicts = [name for name in required_players if name in ignored_set]
    filtered_required = [name for name in required_players if name not in ignored_set]
    return filtered_required, ignored_players, conflicts


def _compute_constraint_state(
    required_players: list[str],
    ignored_players: list[str],
    previous_required_signature: str | None,
    previous_ignored_signature: str | None,
) -> ConstraintState:
    required_players, ignored_players, constraint_conflicts = resolve_player_constraint_conflicts(
        required_players, ignored_players
    )
    required_players_signature = _players_signature(required_players)
    ignored_players_signature = _players_signature(ignored_players)
    constraints_changed = required_players_signature != (
        previous_required_signature or ""
    ) or ignored_players_signature != (previous_ignored_signature or "")
    return {
        "required_players": required_players,
        "ignored_players": ignored_players,
        "constraint_conflicts": constraint_conflicts,
        "required_players_signature": required_players_signature,
        "ignored_players_signature": ignored_players_signature,
        "constraints_changed": constraints_changed,
    }


def setup_services_and_config(force_update: bool) -> SetupData:
    """Set up services, load config, and initialize shared data."""
    config: Config = load_config()
    etr_username: str = config["etr_username"]
    etr_password: str = config["etr_password"]
    spreadsheet_id: str = config["spreadsheet_id"]
    fetch_flabs_data = bool(config.get("fetch_flabs_data", True))

    sheet = build_dfs_sheet_service(spreadsheet_id=spreadsheet_id)

    webhook = config["discord_webhook"]
    bot = WebhookSender(webhook, chunk_messages=True)
    send_notifications = bool(config.get("send_notifications", True))
    lineup_notification_delta_threshold = float(config.get("lineup_notification_delta_threshold", 0.0))
    top_lineups_count = int(config.get("top_lineups_count", 5))
    must_have_min_appearances = int(config.get("must_have_min_appearances", 4))
    min_lineup_diff = int(config.get("min_lineup_diff", 2))
    topn_structure_notification_enabled = bool(config.get("topn_structure_notification_enabled", True))
    topn_structure_notification_cooldown_minutes = int(config.get("topn_structure_notification_cooldown_minutes", 15))
    topn_structure_exposure_move_threshold = float(config.get("topn_structure_exposure_move_threshold", 20.0))
    topn_structure_stabilization_runs = int(config.get("topn_structure_stabilization_runs", 2))
    topn_structure_movers_count = int(config.get("topn_structure_movers_count", 5))
    topn_structure_movers_hard_cap = int(config.get("topn_structure_movers_hard_cap", 7))
    topn_structure_tier_max_names = int(config.get("topn_structure_tier_max_names", 8))
    discord_components_v2 = bool(config.get("discord_components_v2", True))
    notify_lineups = config.get("notify_lineups", default_notify_lineups())

    last_updated = read_last_updated(LAST_UPDATED_FILE)
    last_updated_etr = cast(datetime | None, last_updated.get("etr_last_updated"))
    last_updated_flabs = cast(datetime | None, last_updated.get("flabs_last_updated"))
    previous_required_sig = cast(str | None, last_updated.get("required_players_signature"))
    previous_ignored_sig = cast(str | None, last_updated.get("ignored_players_signature"))

    constraint_state = _compute_constraint_state(
        required_players=sheet.get_required_players(),
        ignored_players=sheet.get_ignored_players(),
        previous_required_signature=previous_required_sig,
        previous_ignored_signature=previous_ignored_sig,
    )
    required_players = constraint_state["required_players"]
    ignored_players = constraint_state["ignored_players"]
    constraint_conflicts = constraint_state["constraint_conflicts"]
    if constraint_conflicts:
        logger = logging.getLogger(__name__)
        logger.warning(
            "Ignored players override required players for: %s",
            ", ".join(constraint_conflicts),
        )

    flabs_service: FlabsService | None = None
    flabs_disabled = not fetch_flabs_data
    logger = logging.getLogger(__name__)
    if flabs_disabled:
        logger.info("FLabs disabled by config; skipping login and fetch.")
    else:
        flabs_username: str = config["flabs_username"]
        flabs_password: str = config["flabs_password"]
        flabs_service = FlabsService(flabs_username, flabs_password)
        flabs_service.login()

        if not flabs_service.is_logged_in:
            logger.error("FantasyLabs Login failed; continuing without FLabs data.")
            flabs_service = None

    etr_service = _login_etr(etr_username, etr_password, logger)

    if not getattr(etr_service, "is_logged_in", True):
        logger.warning("ETR login failed; continuing without fresh ETR session.")

    return {
        "config": config,
        "sheet": sheet,
        "bot": bot,
        "send_notifications": send_notifications,
        "lineup_notification_delta_threshold": lineup_notification_delta_threshold,
        "top_lineups_count": top_lineups_count,
        "must_have_min_appearances": must_have_min_appearances,
        "min_lineup_diff": min_lineup_diff,
        "topn_structure_notification_enabled": topn_structure_notification_enabled,
        "topn_structure_notification_cooldown_minutes": topn_structure_notification_cooldown_minutes,
        "topn_structure_exposure_move_threshold": topn_structure_exposure_move_threshold,
        "topn_structure_stabilization_runs": topn_structure_stabilization_runs,
        "topn_structure_movers_count": topn_structure_movers_count,
        "topn_structure_movers_hard_cap": topn_structure_movers_hard_cap,
        "topn_structure_tier_max_names": topn_structure_tier_max_names,
        "discord_components_v2": discord_components_v2,
        "spreadsheet_id": spreadsheet_id,
        "notify_lineups": notify_lineups,
        "last_updated_etr": last_updated_etr,
        "last_updated_flabs": last_updated_flabs,
        "required_players": required_players,
        "ignored_players": ignored_players,
        "constraint_conflicts": constraint_conflicts,
        "required_players_signature": constraint_state["required_players_signature"],
        "ignored_players_signature": constraint_state["ignored_players_signature"],
        "constraints_changed": constraint_state["constraints_changed"],
        "flabs_service": flabs_service,
        "flabs_disabled": flabs_disabled,
        "etr_service": etr_service,
        "force_update": force_update,
    }


def _check_flabs_metadata(
    setup_data: SetupData, last_updated_flabs: datetime | None, logger: logging.Logger
) -> tuple[Any, datetime | None, bool]:
    """Return (metadata, updated_at, changed) for FLabs, without a network call when disabled."""
    if setup_data.get("flabs_disabled", False):
        logger.info("FLabs disabled by config; skipping metadata check.")
        return {}, None, False
    flabs_service = setup_data["flabs_service"]
    if flabs_service is None:
        logger.warning("Skipping FLabs metadata check; not logged in.")
        return {}, last_updated_flabs or datetime.now(timezone.utc), False
    flabs_provider = FlabsProvider(flabs_service.session, logger)
    flabs_update = flabs_provider.check_update(previous_updated_at=last_updated_flabs)
    metadata = flabs_update.metadata
    logger.info(f"Metadata received: {metadata}")
    return metadata, cast(datetime, flabs_update.updated_at), flabs_update.changed


def _login_etr(username: str, password: str, logger: logging.Logger) -> EtrService:
    service = EtrService(username, password)
    try:
        service.login()
    except (requests.RequestException, OSError) as exc:
        logger.warning("ETR requests login failed: %s", exc)
    return service


def _check_etr_update(
    setup_data: SetupData, last_updated_etr: datetime | None, logger: logging.Logger
) -> tuple[ProviderUpdate, datetime]:
    etr_service = setup_data["etr_service"]
    etr_provider = EtrProvider(etr_service, logger)
    etr_update = etr_provider.check_update(previous_updated_at=last_updated_etr)
    if not etr_update.metadata.get("response"):
        logger.warning("Failed to retrieve ETR projections.")

    last_updated_on_etr = etr_update.updated_at or last_updated_etr or datetime.now(timezone.utc)
    logger.info("ETR projections last updated: %s", last_updated_on_etr.isoformat())
    return etr_update, last_updated_on_etr


def check_update_conditions(setup_data: SetupData) -> bool:
    """Check if updates are needed."""
    logger = logging.getLogger(__name__)
    force_update = setup_data["force_update"]
    constraints_changed = setup_data["constraints_changed"]
    last_updated_etr = setup_data["last_updated_etr"]
    last_updated_flabs = setup_data["last_updated_flabs"]

    metadata, flabs_created_dt, flabs_changed = _check_flabs_metadata(setup_data, last_updated_flabs, logger)
    etr_update, last_updated_on_etr = _check_etr_update(setup_data, last_updated_etr, logger)
    etr_changed = etr_update.changed

    setup_data.update(
        {
            "flabs_created_dt": flabs_created_dt,
            "flabs_changed": flabs_changed,
            "last_updated_on_etr": last_updated_on_etr,
            "etr_changed": etr_changed,
            "etr_response": etr_update.metadata.get("response"),
            "etr_projections": etr_update.metadata.get("projections"),
            "metadata": metadata,
        }
    )

    if force_update:
        logger.info("Force update triggered. Processing update regardless of timestamps.")
        return True
    if not constraints_changed and not etr_changed and not flabs_changed:
        logger.info(
            "No new updates detected from ETR or FLabs and no ignored/required player changes detected. Exiting."
        )
        return False
    return True
