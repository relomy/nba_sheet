from __future__ import annotations

import logging
import os
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from nba_sheet import config as app_config
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.implementations.flabs_service import FlabsService
from nba_sheet.services.implementations.schedule.nba_schedule_service import (
    get_team_matchups,
    get_team_tipoffs,
)
from nba_sheet.services.pipeline_types import UpdateCheck
from nba_sheet.services.player_deltas_service import load_etr_player_data, save_etr_player_data
from nba_sheet.services.projections.provider_normalizer import normalize_projection_table
from nba_sheet.services.providers.flabs_provider import FlabsProvider
from nba_sheet.services.schedule_enrichment import enrich_records_with_schedule
from nba_sheet.services.types import (
    EtrFetchResult,
    FlabsFetchResult,
    ProjectionTable,
    ScheduleEnrichableTable,
    ScheduleResult,
    TeamMatchups,
    TeamTipoffs,
)

ETR_CACHE_FILE = str(app_config.etr_player_data_path())
ETR_CACHE_MAX_AGE_SECONDS = 3600
FLABS_CSV_CACHE = str(app_config.flabs_csv_cache_path())
_EASTERN = ZoneInfo("America/New_York")


def _cache_age_seconds(path: str, now: datetime) -> float | None:
    if not os.path.exists(path):
        return None
    cache_dt = datetime.fromtimestamp(os.path.getmtime(path), UTC)
    return (now - cache_dt).total_seconds()


def _etr_tables(check: UpdateCheck, logger: logging.Logger) -> tuple[ProjectionTable, ProjectionTable]:
    fetched = check.etr_projections
    if fetched is None:
        logger.warning("No valid ETR response available; skipping ETR parse.")
        return {}, {}
    return normalize_projection_table(fetched.records), normalize_projection_table(fetched.records_all)


def slate_date(at: datetime) -> date:
    """The slate's date: an ETR table is for the games of the Eastern day it was updated."""
    return at.astimezone(_EASTERN).date()


def _fresh_cached_etr(now: datetime, logger: logging.Logger, *, can_reparse: bool) -> ProjectionTable:
    """The cached ETR table when it is recent enough to use and can be read, else empty.

    A cache written before ownership was marked cannot tell a missing value from a real 0. With a fresh parse
    to fall back on it is skipped; without one it is used with every ownership marked missing.
    """
    cache_age = _cache_age_seconds(ETR_CACHE_FILE, now)
    if cache_age is None or cache_age > ETR_CACHE_MAX_AGE_SECONDS:
        return {}
    try:
        cached = load_etr_player_data()
    except (OSError, ValueError):
        logger.warning("Cached ETR projections could not be read; ignoring them.", exc_info=True)
        return {}
    if not all("DK Own Missing" in record for record in cached.values()):
        if can_reparse:
            return {}
        for record in cached.values():
            record["DK Own Missing"] = True
    return normalize_projection_table(cached)


def _cached_etr_to_use(now: datetime, logger: logging.Logger, *, can_reparse: bool) -> ProjectionTable:
    table = _fresh_cached_etr(now, logger, can_reparse=can_reparse)
    if table:
        logger.info("Using cached ETR projections (age %.0fs).", _cache_age_seconds(ETR_CACHE_FILE, now))
    return table


def _rerun_table(
    check: UpdateCheck, fetched: ProjectionTable, now: datetime, logger: logging.Logger, *, constraints_changed: bool
) -> tuple[ProjectionTable, bool]:
    """The table for a run that has to solve again, and whether there is one."""
    if fetched:
        save_etr_player_data(fetched)
        return fetched, True
    from_cache = constraints_changed and check.etr_slate_open
    cached = _cached_etr_to_use(now, logger, can_reparse=False) if from_cache else {}
    if not cached:
        logger.info("ETR projections not available yet; continuing without ETR updates.")
    return cached, bool(cached)


def can_solve_pending_change(check: UpdateCheck, now: datetime) -> bool:
    """Whether a run with nothing new can still solve a locked or ignored player change."""
    if not check.etr_slate_open:
        return False
    return check.etr_projections is not None or bool(
        _fresh_cached_etr(now, logging.getLogger(__name__), can_reparse=False)
    )


def fetch_etr_data(
    check: UpdateCheck, etr_service: EtrService, *, force_update: bool, constraints_changed: bool, now: datetime
) -> EtrFetchResult:
    """Fetch or load cached ETR data.

    ``constraints_changed`` means the ETR lineup still has to be solved with the locked and ignored players, so
    with nothing fetched a fresh cache is solved from, while ``check.etr_slate_open``.
    """
    logger = logging.getLogger(__name__)
    etr_changed = check.etr_changed
    last_updated_on_etr = check.last_updated_on_etr
    data_dict, data_dict_all = _etr_tables(check, logger)
    etr_data_available = False

    if etr_changed or force_update or constraints_changed:
        data_dict, etr_data_available = _rerun_table(
            check, data_dict, now, logger, constraints_changed=constraints_changed
        )
    else:
        cached = _cached_etr_to_use(now, logger, can_reparse=bool(data_dict))
        if cached:
            data_dict, etr_data_available = cached, True
        if not etr_data_available:
            logger.info("Cached ETR projections too old or missing; re-parsing ETR.")
            if data_dict:
                etr_data_available = True
                save_etr_player_data(data_dict)
            else:
                logger.info("ETR projections not available yet; continuing without ETR updates.")

    # A cached table comes without ETR's full one, and FantasyLabs names are matched against the full one.
    return data_dict, data_dict_all or data_dict, etr_data_available, last_updated_on_etr


def fetch_flabs_data(
    check: UpdateCheck, flabs_service: FlabsService | None, *, flabs_disabled: bool, force_update: bool
) -> FlabsFetchResult:
    """Fetch or load cached FLabs data."""
    logger = logging.getLogger(__name__)
    if flabs_disabled:
        logger.info("FLabs disabled by config; skipping fetch.")
        return {}, None

    flabs_changed = check.flabs_changed
    metadata = check.metadata
    flabs_created_dt = check.flabs_created_dt

    if flabs_service is None:
        logger.warning("Skipping FLabs fetch; not logged in.")
        return {}, flabs_created_dt

    flabs_dict: ProjectionTable = {}
    provider = FlabsProvider(flabs_service.session, logger)
    if flabs_changed or force_update:
        fetched = provider.fetch(metadata=metadata, save_to=FLABS_CSV_CACHE)
        flabs_dict = normalize_projection_table(fetched.records)
    else:
        if os.path.exists(FLABS_CSV_CACHE):
            with open(FLABS_CSV_CACHE, "rb") as file:
                csv_bytes = file.read()
            logger.info("Using cached FLabs CSV: %s", FLABS_CSV_CACHE)
            fetched = provider.fetch(metadata=metadata, save_to=None, csv_bytes=csv_bytes)
            flabs_dict = normalize_projection_table(fetched.records)
        else:
            logger.warning("FLabs CSV cache missing; skipping FLabs projections update.")

    return flabs_dict, flabs_created_dt


def get_schedule_data(last_updated_on_etr: datetime, now: datetime) -> ScheduleResult:
    """Get team tipoffs and matchups."""
    logger = logging.getLogger(__name__)
    day = slate_date(last_updated_on_etr)

    team_tipoffs: TeamTipoffs = get_team_tipoffs(day, logger=logger, now=now)
    team_matchups: TeamMatchups = get_team_matchups(day, logger=logger, now=now)
    return team_tipoffs, team_matchups


def enrich_with_schedule(
    data_dict: ScheduleEnrichableTable,
    flabs_dict: ScheduleEnrichableTable,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
) -> None:
    """Enrich data with schedule information."""
    enrich_records_with_schedule(data_dict, team_tipoffs, team_matchups)
    enrich_records_with_schedule(flabs_dict, team_tipoffs, team_matchups)
