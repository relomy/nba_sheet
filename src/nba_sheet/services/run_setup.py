from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any, cast

from dfs_common.discord import WebhookSender

from nba_sheet import clock
from nba_sheet import config as app_config
from nba_sheet.services.etr_alerts import send_etr_alerts
from nba_sheet.services.etr_cooldown import (
    ACCOUNT_BLOCKED,
    AFTER_LAST_TIP,
    INTERVAL_NOT_ELAPSED,
    CooldownDecision,
    EtrCooldown,
)
from nba_sheet.services.file_handler import read_last_updated
from nba_sheet.services.implementations.etr_service import ETR_HTTP_ERRORS, EtrService
from nba_sheet.services.implementations.flabs_service import FlabsService
from nba_sheet.services.pipeline_types import ConstraintState, PipelineSetup, RunConfig, Services, UpdateCheck
from nba_sheet.services.player_constraints import resolve_player_constraint_conflicts
from nba_sheet.services.providers.etr_provider import EtrProvider
from nba_sheet.services.providers.flabs_provider import FlabsProvider
from nba_sheet.services.providers.models import ProviderUpdate
from nba_sheet.services.sheets_service import build_dfs_sheet_service
from nba_sheet.services.slate_window import production_slate_window
from nba_sheet.services.types import Config

LAST_UPDATED_FILE = str(app_config.last_updated_path())


def load_config() -> Config:
    return app_config.load_config()


def _players_signature(players: list[str]) -> str:
    normalized = sorted({name.strip() for name in players if name and name.strip()})
    return "|".join(normalized)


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


def setup_services_and_config(force_update: bool) -> PipelineSetup:
    """Set up services, load config, and initialize shared data."""
    # The services below are long-lived within the run, so each gets the clock as a callable: the cooldown,
    # the cookie jar and the sheet stamp times that come minutes after the run started.
    utc_now = partial(clock.now, UTC)
    config: Config = load_config()
    etr_username: str = config["etr_username"]
    etr_password: str = config["etr_password"]
    spreadsheet_id: str = config["spreadsheet_id"]
    fetch_flabs_data = bool(config.get("fetch_flabs_data", True))

    sheet = build_dfs_sheet_service(spreadsheet_id=spreadsheet_id, now=clock.now)

    webhook = config["discord_webhook"]
    bot = WebhookSender(webhook, chunk_messages=True)
    top_lineups_count = int(config.get("top_lineups_count", 5))
    must_have_min_appearances = int(config.get("must_have_min_appearances", 4))
    min_lineup_diff = int(config.get("min_lineup_diff", 2))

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
        flabs_service = FlabsService(flabs_username, flabs_password, now=utc_now)
        flabs_service.login()

        if not flabs_service.is_logged_in:
            logger.error("FantasyLabs Login failed; continuing without FLabs data.")
            flabs_service = None

    etr_cooldown = EtrCooldown(app_config.etr_cooldown_path(), utc_now, production_slate_window)
    etr_decision = etr_cooldown.begin()
    etr_service, etr_decision = _login_etr(etr_username, etr_password, logger, etr_decision, etr_cooldown, utc_now)

    run_config = RunConfig(
        notification_settings=app_config.notification_settings(config),
        top_lineups_count=top_lineups_count,
        must_have_min_appearances=must_have_min_appearances,
        min_lineup_diff=min_lineup_diff,
        last_updated_etr=last_updated_etr,
        last_updated_flabs=last_updated_flabs,
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        required_players_signature=constraint_state["required_players_signature"],
        ignored_players_signature=constraint_state["ignored_players_signature"],
        constraints_changed=constraint_state["constraints_changed"],
        force_update=force_update,
    )
    services = Services(
        sheet=sheet,
        bot=bot,
        flabs_service=flabs_service,
        flabs_disabled=flabs_disabled,
        etr_service=etr_service,
        etr_cooldown=etr_cooldown,
        etr_decision=etr_decision,
    )
    return PipelineSetup(config=run_config, services=services)


def _check_flabs_metadata(
    services: Services, last_updated_flabs: datetime | None, logger: logging.Logger, now: Callable[[], datetime]
) -> tuple[Any, datetime | None, bool]:
    """Return (metadata, updated_at, changed) for FLabs, without a network call when disabled."""
    if services.flabs_disabled:
        logger.info("FLabs disabled by config; skipping metadata check.")
        return {}, None, False
    flabs_service = services.flabs_service
    if flabs_service is None:
        logger.warning("Skipping FLabs metadata check; not logged in.")
        return {}, last_updated_flabs or now(), False
    flabs_provider = FlabsProvider(flabs_service.session, logger)
    flabs_update = flabs_provider.check_update(previous_updated_at=last_updated_flabs, now=now)
    metadata = flabs_update.metadata
    logger.info(f"Metadata received: {metadata}")
    return metadata, cast(datetime, flabs_update.updated_at), flabs_update.changed


def _try_login(service: EtrService, logger: logging.Logger) -> bool:
    try:
        service.login()
    except (*ETR_HTTP_ERRORS, OSError) as exc:
        logger.warning("ETR requests login failed: %s", exc)
    logged_in = bool(getattr(service, "is_logged_in", True))
    if not logged_in:
        logger.warning("ETR login failed; continuing without fresh ETR session.")
    return logged_in


def _warn_unrecorded(saved: bool, what: str, logger: logging.Logger) -> None:
    if not saved:
        logger.error("ETR %s could not be recorded; the next run may contact ETR sooner than intended.", what)


def _login_etr(
    username: str,
    password: str,
    logger: logging.Logger,
    decision: CooldownDecision,
    cooldown: EtrCooldown,
    now: Callable[[], datetime],
) -> tuple[EtrService, CooldownDecision]:
    """Requests login, skipped while the shared cooldown denies ETR contact.

    A failed login starts or extends the shared cooldown even if the browser fallback then succeeds.
    Returns the service and the decision to use for the fetch: a block page seen by the login stops the
    browser fallback in this run.
    """
    service = EtrService(username, password, now=now)
    if not decision.allowed:
        return service, decision
    if _try_login(service, logger):
        return service, decision
    if service.account_blocked:
        _warn_unrecorded(cooldown.record_failure(ACCOUNT_BLOCKED), "account block", logger)
        return service, cooldown.peek()
    _warn_unrecorded(cooldown.record_login_failure(), "login outcome", logger)
    return service, decision


def _record_etr_outcome(
    cooldown: EtrCooldown, update: ProviderUpdate, failure: str | None, logger: logging.Logger
) -> None:
    """A usable requests fetch clears the cooldown; a browser fetch leaves it as the login left it.

    A browser fetch tells the alerts it delivered. A categorised failure extends the cooldown;
    a lock-held skip hands back the override.
    """
    response = update.metadata.get("response")
    if response:
        if update.metadata.get("via_browser"):
            _warn_unrecorded(cooldown.record_browser_delivery(), "fetch outcome", logger)
        else:
            _warn_unrecorded(cooldown.record_success(), "fetch outcome", logger)
    elif update.metadata.get("not_published"):
        _warn_unrecorded(cooldown.record_success(), "fetch outcome", logger)  # ETR answered: contact succeeded
    elif failure is not None:
        _warn_unrecorded(cooldown.record_failure(failure), "fetch outcome", logger)
    else:
        _warn_unrecorded(cooldown.release_pre_tip(), "pre-tip release", logger)


def _warn_if_no_projections(update: ProviderUpdate, logger: logging.Logger) -> None:
    if not update.metadata.get("response") and not update.metadata.get("not_published"):
        logger.warning("Failed to retrieve ETR projections.")


def _fetch_etr_update(
    services: Services, last_updated_etr: datetime | None, logger: logging.Logger, now: Callable[[], datetime]
) -> ProviderUpdate:
    """Contact ETR unless the cooldown forbids it; a skip keeps the previous timestamp."""
    decision = services.etr_decision
    if not decision.allowed:
        until = decision.until.isoformat() if decision.until else "unknown"
        if decision.category == AFTER_LAST_TIP:
            logger.info("ETR fetch skipped: every game today has tipped off; ETR resumes the next day.")
        elif decision.category == INTERVAL_NOT_ELAPSED:
            logger.info("ETR fetch skipped: minimum fetch interval has not elapsed; next fetch allowed at %s", until)
        else:
            logger.info("ETR fetch skipped: category=%s resume_at=%s", decision.category, until)
        send_etr_alerts(services.etr_cooldown, services.bot, logger)
        return ProviderUpdate(changed=False, updated_at=last_updated_etr, metadata={"response": None})
    etr_provider = EtrProvider(services.etr_service, logger)
    etr_update = etr_provider.check_update(previous_updated_at=last_updated_etr, now=now)
    _record_etr_outcome(services.etr_cooldown, etr_update, etr_provider.failure_category, logger)
    _warn_if_no_projections(etr_update, logger)
    send_etr_alerts(services.etr_cooldown, services.bot, logger)
    return etr_update


def _check_etr_update(
    services: Services, last_updated_etr: datetime | None, logger: logging.Logger, now: Callable[[], datetime]
) -> tuple[ProviderUpdate, datetime, bool]:
    """Return the provider's update, the ETR update time to use, and whether that time is made up."""
    etr_update = _fetch_etr_update(services, last_updated_etr, logger, now)

    if etr_update.updated_at is not None:
        last_updated_on_etr, is_fallback = etr_update.updated_at, etr_update.updated_at_is_fallback
    elif last_updated_etr is not None:
        last_updated_on_etr, is_fallback = last_updated_etr, False
    else:
        last_updated_on_etr, is_fallback = now(), True
    logger.info("ETR projections last updated: %s", last_updated_on_etr.isoformat())
    return etr_update, last_updated_on_etr, is_fallback


def check_update_conditions(
    config: RunConfig, services: Services, now: Callable[[], datetime]
) -> tuple[bool, UpdateCheck]:
    """Check if updates are needed; return the decision to continue and the check outcome.

    ``now`` is a callable: a fallback update time is stamped when the fallback happens, after the network fetches.
    """
    logger = logging.getLogger(__name__)

    metadata, flabs_created_dt, flabs_changed = _check_flabs_metadata(services, config.last_updated_flabs, logger, now)
    etr_update, last_updated_on_etr, etr_updated_at_is_fallback = _check_etr_update(
        services, config.last_updated_etr, logger, now
    )
    etr_changed = etr_update.changed

    check = UpdateCheck(
        flabs_created_dt=flabs_created_dt,
        flabs_changed=flabs_changed,
        last_updated_on_etr=last_updated_on_etr,
        etr_updated_at_is_fallback=etr_updated_at_is_fallback,
        etr_changed=etr_changed,
        etr_response=etr_update.metadata.get("response"),
        etr_projections=etr_update.metadata.get("projections"),
        metadata=metadata,
    )

    if config.force_update:
        logger.info("Force update triggered. Processing update regardless of timestamps.")
        return True, check
    if not config.constraints_changed and not etr_changed and not flabs_changed:
        logger.info(
            "No new updates detected from ETR or FLabs and no ignored/required player changes detected. Exiting."
        )
        return False, check
    return True, check
