from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import partial
from typing import Any, cast

from dfs_common.discord import WebhookSender

from nba_sheet import clock
from nba_sheet import config as app_config
from nba_sheet.services.data_fetch import can_solve_pending_change, slate_date
from nba_sheet.services.etr_alerts import send_etr_alerts
from nba_sheet.services.etr_cooldown import (
    ACCOUNT_BLOCKED,
    AFTER_LAST_TIP,
    CONTACT_LOCK_HELD,
    INTERVAL_NOT_ELAPSED,
    NBA_SCHEDULE,
    STATE_WRITE_FAILED,
    CooldownDecision,
    EtrCooldown,
)
from nba_sheet.services.etr_outcome import EtrUpdate, Failed, NotAttempted, record_outcome, warn_unrecorded
from nba_sheet.services.etr_status import EtrStatus
from nba_sheet.services.file_handler import constraints_signature, read_last_updated
from nba_sheet.services.implementations.etr_service import ETR_HTTP_ERRORS, EtrService
from nba_sheet.services.implementations.flabs_service import FlabsService
from nba_sheet.services.pipeline_types import ConstraintState, PipelineSetup, RunConfig, Services, UpdateCheck
from nba_sheet.services.player_constraints import resolve_player_constraint_conflicts
from nba_sheet.services.providers.etr_provider import EtrProvider
from nba_sheet.services.providers.flabs_provider import FlabsProvider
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

    signature = constraints_signature(
        constraint_state["required_players_signature"], constraint_state["ignored_players_signature"]
    )
    solved_signature = last_updated.get("etr_constraints_signature", constraints_signature(None, None))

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

    etr_cooldown = EtrCooldown(app_config.etr_cooldown_path(), utc_now, production_slate_window, nba_scheduling=True)
    etr_service, etr_decision = _begin_etr(etr_username, etr_password, logger, etr_cooldown, utc_now)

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
        etr_constraints_pending=signature != solved_signature,
        etr_constraints_unsolved=signature == last_updated.get("etr_unsolved_signature"),
    )
    services = Services(
        sheet=sheet,
        bot=bot,
        flabs_service=flabs_service,
        flabs_disabled=flabs_disabled,
        etr_service=etr_service,
        etr_cooldown=etr_cooldown,
        etr_decision=etr_decision,
        etr_status=EtrStatus(app_config.etr_status_path(), utc_now),
    )
    return PipelineSetup(config=run_config, services=services)


def _check_flabs_metadata(
    services: Services, last_updated_flabs: datetime | None, logger: logging.Logger, now: datetime
) -> tuple[Any, datetime | None, bool]:
    """Return (metadata, updated_at, changed) for FLabs, without a network call when disabled."""
    if services.flabs_disabled:
        logger.info("FLabs disabled by config; skipping metadata check.")
        return {}, None, False
    flabs_service = services.flabs_service
    if flabs_service is None:
        logger.warning("Skipping FLabs metadata check; not logged in.")
        return {}, last_updated_flabs or now, False
    flabs_provider = FlabsProvider(flabs_service.session, logger)
    flabs_update = flabs_provider.check_update(previous_updated_at=last_updated_flabs, now=now)
    metadata = flabs_update.metadata
    logger.info(f"Metadata received: {metadata}")
    return metadata, cast(datetime, flabs_update.updated_at), flabs_update.changed


@dataclass(frozen=True)
class SignInBlocked(CooldownDecision):
    """This run's sign-in drew a block page or a 429: the fetch is skipped, but the attempt failed."""


def _reported(why: CooldownDecision, update: EtrUpdate) -> EtrUpdate:
    """The skip as the status file should see it."""
    if isinstance(why, SignInBlocked):
        return replace(update, outcome=Failed(cast(str, why.category)))
    return update


def _try_login(service: EtrService, logger: logging.Logger) -> bool:
    try:
        service.login()
    except (*ETR_HTTP_ERRORS, OSError) as exc:
        logger.warning("ETR requests login failed: %s", exc)
    logged_in = bool(getattr(service, "is_logged_in", True))
    if not logged_in:
        logger.warning("ETR login failed; continuing without fresh ETR session.")
    return logged_in


def _login_terminal_category(service: EtrService) -> str | None:
    return getattr(service, "terminal_failure", None) or (ACCOUNT_BLOCKED if service.account_blocked else None)


def login_etr(
    username: str,
    password: str,
    logger: logging.Logger,
    decision: CooldownDecision,
    cooldown: EtrCooldown,
    now: clock.Now,  # the service's cookie jar stamps and expires cookies as time passes
    service_factory: Callable[..., EtrService] = EtrService,
) -> tuple[EtrService, CooldownDecision]:
    """Requests login, skipped while the shared cooldown denies ETR contact.

    A failed login starts or extends the shared cooldown even if the browser fallback then succeeds.
    Returns the service and the decision to use for the fetch: a block page seen by the login stops the
    browser fallback in this run.
    """
    service = service_factory(username, password, now=now)
    if not decision.allowed:
        return service, decision
    if _try_login(service, logger) or getattr(service, "sign_in_capped", False):
        return service, decision  # at the daily limit nothing failed; the browser may still hold a session
    terminal = _login_terminal_category(service)
    if terminal is not None:
        record_outcome(cooldown, Failed(terminal), logger)
        return service, SignInBlocked(False, terminal, cooldown.next_contact().decision.until)
    warn_unrecorded(cooldown.record_login_failure(), "login outcome", logger)
    return service, decision


def _contact_lock(cooldown: EtrCooldown, logger: logging.Logger):
    try:
        # NFL only takes this lock for admission, never during network I/O.
        lock = cooldown.contact_lock(wait_seconds=0.1)
    except OSError:
        logger.exception("ETR contact lock could not be opened")
        return None, CooldownDecision(False, STATE_WRITE_FAILED)
    return lock, CooldownDecision(False, CONTACT_LOCK_HELD)


def _begin_etr(
    username: str, password: str, logger: logging.Logger, cooldown: EtrCooldown, now: clock.Now
) -> tuple[EtrService, CooldownDecision]:
    lock, denied = _contact_lock(cooldown, logger)
    if lock is None:
        decision = cooldown.peek() if denied.category == CONTACT_LOCK_HELD else denied
        return EtrService(username, password, now=now), denied if decision.allowed else decision
    with lock:
        decision = cooldown.begin()
        hold = cooldown.independent_contact_hold() if decision.allowed else None
        return login_etr(username, password, logger, hold or decision, cooldown, now)


def _log_etr_skip(decision: CooldownDecision, logger: logging.Logger) -> None:
    until = decision.until.isoformat() if decision.until else "unknown"
    if decision.category == AFTER_LAST_TIP:
        logger.info("ETR fetch skipped: every game today has tipped off; ETR resumes the next day.")
    elif decision.category == NBA_SCHEDULE:
        if decision.until is None:
            logger.info("ETR fetch skipped: no NBA games today.")
        elif decision.nba_release is not None:
            logger.info(
                "ETR fetch skipped: NBA projections are due at %s; next fetch allowed at %s.",
                decision.nba_release.isoformat(),
                until,
            )
        else:
            logger.info("ETR fetch skipped: NBA projections are due at %s.", until)
    elif decision.category == INTERVAL_NOT_ELAPSED:
        logger.info("ETR fetch skipped: minimum fetch interval has not elapsed; next fetch allowed at %s", until)
    else:
        logger.info("ETR fetch skipped: category=%s resume_at=%s", decision.category, until)


def fetch_etr_update(
    services: Services,
    last_updated_etr: datetime | None,
    logger: logging.Logger,
    now: datetime,
    *,
    fetch_html: Callable[..., str] | None = None,
    lock_path: str | None = None,
) -> EtrUpdate:
    """Contact ETR unless the cooldown forbids it; a skip keeps the previous timestamp."""

    def skip(why: CooldownDecision) -> EtrUpdate:
        update = _skip_etr_update(services, why, last_updated_etr, logger)
        checked = services.etr_status.report_nba(services.etr_cooldown, _reported(why, update))
        return replace(update, last_check=checked)

    decision = services.etr_decision
    if not decision.allowed:
        return skip(decision)
    lock, denied = _contact_lock(services.etr_cooldown, logger)
    if lock is None:
        return skip(denied)
    with lock:
        hold = services.etr_cooldown.independent_contact_hold()
        if hold is None:
            etr_provider = EtrProvider(
                services.etr_service,
                logger,
                fetch_html=fetch_html,
                lock_path=lock_path,
                contact_hold=services.etr_cooldown.independent_contact_hold,
            )
            etr_update = etr_provider.check_update(previous_updated_at=last_updated_etr, now=now)
            record_outcome(services.etr_cooldown, etr_update.outcome, logger)
    if hold is not None:
        return skip(hold)
    checked = services.etr_status.report_nba(services.etr_cooldown, etr_update)
    send_etr_alerts(services.etr_cooldown, services.bot, logger)
    return replace(etr_update, last_check=checked)


def _skip_etr_update(
    services: Services, decision: CooldownDecision, previous: datetime | None, logger: logging.Logger
) -> EtrUpdate:
    _log_etr_skip(decision, logger)
    if decision.category != NBA_SCHEDULE:
        send_etr_alerts(services.etr_cooldown, services.bot, logger)
    return EtrUpdate(changed=False, updated_at=previous, updated_at_is_fallback=False, outcome=NotAttempted(decision))


def _check_etr_update(
    services: Services,
    last_updated_etr: datetime | None,
    logger: logging.Logger,
    now: datetime,
    **provider_options: Any,
) -> tuple[EtrUpdate, datetime, bool]:
    """Return the provider's update, the ETR update time to use, and whether that time is made up."""
    etr_update = fetch_etr_update(services, last_updated_etr, logger, now, **provider_options)

    if etr_update.updated_at is not None:
        last_updated_on_etr, is_fallback = etr_update.updated_at, etr_update.updated_at_is_fallback
    elif last_updated_etr is not None:
        last_updated_on_etr, is_fallback = last_updated_etr, False
    else:
        last_updated_on_etr, is_fallback = now, True
    logger.info("ETR projections last updated: %s", last_updated_on_etr.isoformat())
    return etr_update, last_updated_on_etr, is_fallback


def _has_work(config: RunConfig, check: UpdateCheck, now: datetime) -> bool:
    """Whether anything is new, or a locked or ignored player change can now get its ETR lineup."""
    if config.constraints_changed or check.etr_changed or check.flabs_changed:
        return True
    if not config.etr_constraints_pending:
        return False
    # A change the solver found no lineup for waits for something new.
    return not config.etr_constraints_unsolved and can_solve_pending_change(check, now)


def _nothing_to_do_message(config: RunConfig) -> str:
    if config.etr_constraints_pending:
        return "No new updates from ETR or FLabs. A locked or ignored player change is still waiting for an ETR lineup."
    return "No new updates detected from ETR or FLabs and no ignored/required player changes detected."


def _etr_slate_open(decision: CooldownDecision, updated_at: datetime, now: datetime) -> bool:
    return decision.category != AFTER_LAST_TIP and slate_date(updated_at) == slate_date(now)


def check_update_conditions(
    config: RunConfig,
    services: Services,
    now: datetime,
    *,
    fetch_html: Callable[..., str] | None = None,
    lock_path: str | None = None,
) -> tuple[bool, UpdateCheck]:
    """Check if updates are needed; return the decision to continue and the check outcome.

    ``now`` is the run's start; a fallback update time is stamped with it. ``fetch_html`` and ``lock_path``
    replace the ETR browser fetch and its lock file.
    """
    logger = logging.getLogger(__name__)

    metadata, flabs_created_dt, flabs_changed = _check_flabs_metadata(services, config.last_updated_flabs, logger, now)
    etr_update, last_updated_on_etr, etr_updated_at_is_fallback = _check_etr_update(
        services, config.last_updated_etr, logger, now, fetch_html=fetch_html, lock_path=lock_path
    )
    etr_changed = etr_update.changed

    check = UpdateCheck(
        flabs_created_dt=flabs_created_dt,
        flabs_changed=flabs_changed,
        last_updated_on_etr=last_updated_on_etr,
        etr_updated_at_is_fallback=etr_updated_at_is_fallback,
        etr_changed=etr_changed,
        etr_projections=etr_update.projections,
        metadata=metadata,
        etr_check=etr_update.last_check,
        etr_slate_open=_etr_slate_open(services.etr_decision, last_updated_on_etr, now),
    )

    if config.force_update:
        logger.info("Force update triggered. Processing update regardless of timestamps.")
        return True, check
    if not _has_work(config, check, now):
        logger.info("%s Exiting.", _nothing_to_do_message(config))
        return False, check
    return True, check
