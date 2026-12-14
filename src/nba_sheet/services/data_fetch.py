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
from nba_sheet.services.providers.etr_provider import EtrProvider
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


def _cache_age_seconds(path: str, now: datetime) -> float | None:
    if not os.path.exists(path):
        return None
    cache_dt = datetime.fromtimestamp(os.path.getmtime(path), UTC)
    return (now - cache_dt).total_seconds()


def _etr_tables(
    check: UpdateCheck, etr_service: EtrService, logger: logging.Logger
) -> tuple[ProjectionTable, ProjectionTable]:
    fetched = check.etr_projections
    if fetched is None:
        response = check.etr_response
        if not response or not getattr(response, "text", None):
            logger.warning("No valid ETR response available; skipping ETR parse.")
            return {}, {}
        provider = EtrProvider(etr_service=etr_service, logger=logger)
        fetched = provider.fetch(html_content=response.text)
    return normalize_projection_table(fetched.records), normalize_projection_table(fetched.records_all)


def fetch_etr_data(
    check: UpdateCheck, etr_service: EtrService, *, force_update: bool, constraints_changed: bool, now: datetime
) -> EtrFetchResult:
    """Fetch or load cached ETR data."""
    logger = logging.getLogger(__name__)
    etr_changed = check.etr_changed
    last_updated_on_etr = check.last_updated_on_etr
    data_dict, data_dict_all = _etr_tables(check, etr_service, logger)
    etr_data_available = False

    if etr_changed or force_update or constraints_changed:
        if not data_dict:
            logger.info("ETR projections not available yet; continuing without ETR updates.")
        else:
            etr_data_available = True
            save_etr_player_data(data_dict)
    else:
        cache_age = _cache_age_seconds(ETR_CACHE_FILE, now)
        if cache_age is not None and cache_age <= ETR_CACHE_MAX_AGE_SECONDS:
            data_dict = normalize_projection_table(load_etr_player_data())
            etr_data_available = bool(data_dict)
            if etr_data_available:
                logger.info("Using cached ETR projections (age %.0fs).", cache_age)
        if not etr_data_available:
            logger.info("Cached ETR projections too old or missing; re-parsing ETR.")
            if data_dict:
                etr_data_available = True
                save_etr_player_data(data_dict)
            else:
                logger.info("ETR projections not available yet; continuing without ETR updates.")

    return data_dict, data_dict_all, etr_data_available, last_updated_on_etr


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
    eastern = ZoneInfo("America/New_York")
    slate_date: date = last_updated_on_etr.astimezone(eastern).date()

    team_tipoffs: TeamTipoffs = get_team_tipoffs(slate_date, logger=logger, now=now)
    team_matchups: TeamMatchups = get_team_matchups(slate_date, logger=logger, now=now)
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
