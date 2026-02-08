from __future__ import annotations

import logging
import os
from datetime import date, datetime, timezone
from typing import cast
from zoneinfo import ZoneInfo

from services.implementations.etr.parser import EtrParser
from services.implementations.etr.schema import Table
from services.implementations.fantasylabs.FlabsCSVDownloader import FlabsCSVDownloader
from services.implementations.fantasylabs.FlabsParser import FlabsParser
from services.implementations.schedule.nba_schedule_service import (
    get_team_matchups,
    get_team_tipoffs,
)
from services.pipeline_types import SetupData
from services.player_deltas_service import load_etr_player_data, save_etr_player_data
from services.schedule_enrichment import enrich_records_with_schedule
from services.types import (
    EtrFetchResult,
    FlabsFetchResult,
    ProjectionTable,
    ScheduleEnrichableTable,
    ScheduleResult,
    TeamMatchups,
    TeamTipoffs,
)

ETR_CACHE_FILE = "etr_player_data.json"
ETR_CACHE_MAX_AGE_SECONDS = 3600
FLABS_CSV_CACHE = "flabs_projections.csv"


def _cache_age_seconds(path: str) -> float | None:
    if not os.path.exists(path):
        return None
    cache_dt = datetime.fromtimestamp(os.path.getmtime(path), timezone.utc)
    return (datetime.now(timezone.utc) - cache_dt).total_seconds()


def fetch_etr_data(setup_data: SetupData) -> EtrFetchResult:
    """Fetch or load cached ETR data."""
    logger = logging.getLogger(__name__)
    etr_changed = setup_data["etr_changed"]
    force_update = setup_data["force_update"]
    constraints_changed = setup_data["constraints_changed"]
    last_updated_on_etr = setup_data["last_updated_on_etr"]
    response = setup_data["etr_response"]

    parser = EtrParser()
    data_dict: ProjectionTable = {}
    data_dict_all: ProjectionTable = {}
    etr_data_available = False
    data_all_rows = parser.parse_etr_data(response.text, filter_slates=False)
    if data_all_rows:
        data_dict_all = cast(ProjectionTable, EtrParser.list_to_dict(data_all_rows))

    if etr_changed or force_update or constraints_changed:
        data: Table = parser.parse_etr_data(response.text, filter_slates=True)
        if not data:
            logger.info("ETR projections not available yet; continuing without ETR updates.")
        else:
            data_dict = cast(ProjectionTable, EtrParser.list_to_dict(data))
            etr_data_available = True
            save_etr_player_data(data_dict)
    else:
        cache_age = _cache_age_seconds(ETR_CACHE_FILE)
        if cache_age is not None and cache_age <= ETR_CACHE_MAX_AGE_SECONDS:
            data_dict = load_etr_player_data()
            etr_data_available = bool(data_dict)
            if etr_data_available:
                logger.info("Using cached ETR projections (age %.0fs).", cache_age)
        if not etr_data_available:
            logger.info("Cached ETR projections too old or missing; re-parsing ETR.")
            data = parser.parse_etr_data(response.text, filter_slates=True)
            if data:
                data_dict = cast(ProjectionTable, EtrParser.list_to_dict(data))
                etr_data_available = True
                save_etr_player_data(data_dict)
            else:
                logger.info("ETR projections not available yet; continuing without ETR updates.")

    return data_dict, data_dict_all, etr_data_available, last_updated_on_etr


def fetch_flabs_data(setup_data: SetupData) -> FlabsFetchResult:
    """Fetch or load cached FLabs data."""
    logger = logging.getLogger(__name__)
    flabs_changed = setup_data["flabs_changed"]
    force_update = setup_data["force_update"]
    metadata = setup_data["metadata"]
    flabs_created_dt = setup_data["flabs_created_dt"]
    flabs_service = setup_data["flabs_service"]

    if flabs_service is None:
        logger.warning("Skipping FLabs fetch; not logged in.")
        return {}, flabs_created_dt

    flabs_dict: ProjectionTable = {}
    if flabs_changed or force_update:
        downloader: FlabsCSVDownloader = FlabsCSVDownloader(flabs_service.session, logger)
        csv_bytes = downloader.download(metadata, save_to=FLABS_CSV_CACHE)
        logger.info(f"Downloaded CSV: {len(csv_bytes)} bytes")
        if csv_bytes:
            flabs_parser: FlabsParser = FlabsParser(logger)
            csv_rows: list[dict[str, str]] = flabs_parser.read_csv_bytes(csv_bytes)
            flabs_dict = flabs_parser.parse(csv_rows)
    else:
        if os.path.exists(FLABS_CSV_CACHE):
            with open(FLABS_CSV_CACHE, "rb") as file:
                csv_bytes = file.read()
            logger.info("Using cached FLabs CSV: %s", FLABS_CSV_CACHE)
            flabs_parser: FlabsParser = FlabsParser(logger)
            csv_rows: list[dict[str, str]] = flabs_parser.read_csv_bytes(csv_bytes)
            flabs_dict = flabs_parser.parse(csv_rows)
        else:
            logger.warning("FLabs CSV cache missing; skipping FLabs projections update.")

    return flabs_dict, flabs_created_dt


def get_schedule_data(setup_data: SetupData) -> ScheduleResult:
    """Get team tipoffs and matchups."""
    logger = logging.getLogger(__name__)
    last_updated_on_etr = setup_data["last_updated_on_etr"]
    eastern = ZoneInfo("America/New_York")
    slate_date: date = last_updated_on_etr.astimezone(eastern).date()

    team_tipoffs: TeamTipoffs = get_team_tipoffs(slate_date, logger=logger)
    team_matchups: TeamMatchups = get_team_matchups(slate_date, logger=logger)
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
