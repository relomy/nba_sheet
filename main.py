from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date, datetime, timezone
from typing import Any, cast
from zoneinfo import ZoneInfo

from dfs_common.discord import WebhookSender
from pipeline import PipelineDeps, run_pipeline
from services.file_handler import read_last_updated, write_last_updated
from services.dfs_sheet_service import DfsSheetService
from services.sheets_service import build_dfs_sheet_service
from services.implementations.etr.parser import EtrParser
from services.implementations.etr.schema import DictTable, Table
from services.implementations.etr_service import EtrService
from services.implementations.fantasylabs.FlabsCSVDownloader import FlabsCSVDownloader
from services.implementations.fantasylabs.FlabsParser import FlabsParser
from services.implementations.fantasylabs.FlabsProjectionMetadataService import (
    FlabsProjectionMetadataService,
)
from services.implementations.flabs_service import FlabsService
from services.implementations.optimizer import Optimizer
from services.implementations.schedule.nba_schedule_service import (
    get_team_matchups,
    get_team_tipoffs,
)
from services.late_swap import rebalance_for_late_swap
from services.lineup_comparison_handler import (
    generate_compact_change_notifications,
    lineups_effectively_same,
)
from services.lineup_handler import process_lineups
from services.logging_config import setup_logging
from services.player_deltas_service import (
    load_etr_player_data,
    save_etr_player_data,
    save_projection_data,
)
from services.player_name_resolver import resolve_flabs_names
from services.projections.normalize import (
    get_metric_float,
    get_position,
    get_salary_int,
    get_team,
)
from services.projections.parsing import normalize_salary_str, parse_salary_int_optional
from services.schedule_enrichment import enrich_records_with_schedule
from services.sheet_config import SheetNames, SheetRanges
from utils import to_float

LAST_UPDATED_FILE = "last_updated.json"
FLABS_CSV_CACHE = "flabs_projections.csv"
ETR_CACHE_FILE = "etr_player_data.json"
ETR_CACHE_MAX_AGE_SECONDS = 3600
ALIAS_FILE = "player_aliases.json"
UNMATCHED_FILE = "unmatched_players.json"

Config = dict[str, Any]
ProjectionRecord = dict[str, Any]
ProjectionTable = dict[str, ProjectionRecord]
SheetValues = list[list[Any]]
LineupEntry = dict[str, Any]
LineupResult = dict[str, Any]
OptimalLineups = dict[str, LineupResult]


def load_config() -> Config:
    with open("config.json", "r", encoding="utf-8") as file:
        return cast(Config, json.load(file))


def parse_arguments() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Run the ETR lineup updater.")
    parser.add_argument(
        "-f",
        "--force-update",
        action="store_true",
        help="Force an update even if ETR last updated is the same.",
    )
    return parser.parse_args()


def _parse_flabs_created_date(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _cache_age_seconds(path: str) -> float | None:
    if not os.path.exists(path):
        return None
    cache_dt = datetime.fromtimestamp(os.path.getmtime(path), timezone.utc)
    return (datetime.now(timezone.utc) - cache_dt).total_seconds()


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
) -> dict[str, Any]:
    required_players, ignored_players, constraint_conflicts = (
        resolve_player_constraint_conflicts(required_players, ignored_players)
    )
    required_players_signature = _players_signature(required_players)
    ignored_players_signature = _players_signature(ignored_players)
    constraints_changed = (
        required_players_signature != (previous_required_signature or "")
        or ignored_players_signature != (previous_ignored_signature or "")
    )
    return {
        "required_players": required_players,
        "ignored_players": ignored_players,
        "constraint_conflicts": constraint_conflicts,
        "required_players_signature": required_players_signature,
        "ignored_players_signature": ignored_players_signature,
        "constraints_changed": constraints_changed,
    }


def setup_services_and_config(force_update: bool) -> dict[str, Any]:
    """Set up services, load config, and initialize shared data."""
    config: Config = load_config()
    etr_username: str = config["etr_username"]
    etr_password: str = config["etr_password"]
    flabs_username: str = config["flabs_username"]
    flabs_password: str = config["flabs_password"]
    spreadsheet_id: str = config["spreadsheet_id"]

    sheet: DfsSheetService = build_dfs_sheet_service(spreadsheet_id=spreadsheet_id)

    # discord bot
    webhook = config["discord_webhook"]
    bot = WebhookSender(webhook, chunk_messages=True)
    send_notifications = bool(config.get("send_notifications", True))
    notify_lineups = config.get(
        "notify_lineups",
        {
            "ETR DK Points": True,
            "FL DK Points": False,
            "Averaged DK Points": True,
        },
    )

    last_updated = read_last_updated(LAST_UPDATED_FILE)
    last_updated_etr = cast(datetime | None, last_updated.get("etr_last_updated"))
    last_updated_flabs = cast(datetime | None, last_updated.get("flabs_last_updated"))
    previous_required_sig = cast(
        str | None, last_updated.get("required_players_signature")
    )
    previous_ignored_sig = cast(
        str | None, last_updated.get("ignored_players_signature")
    )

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

    # instantiate services
    flabs_service: FlabsService | None = FlabsService(flabs_username, flabs_password)
    flabs_service.login()

    if not flabs_service.is_logged_in:
        logger = logging.getLogger(__name__)
        logger.error("FantasyLabs Login failed; continuing without FLabs data.")
        flabs_service = None

    etr_service: EtrService = EtrService(etr_username, etr_password)
    etr_service.login()

    return {
        "config": config,
        "sheet": sheet,
        "bot": bot,
        "send_notifications": send_notifications,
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
        "etr_service": etr_service,
        "force_update": force_update,
    }


def check_update_conditions(setup_data: dict[str, Any]) -> bool:
    """Check if updates are needed."""
    logger = logging.getLogger(__name__)
    force_update = setup_data["force_update"]
    constraints_changed = setup_data["constraints_changed"]
    last_updated_etr = setup_data["last_updated_etr"]
    last_updated_flabs = setup_data["last_updated_flabs"]

    # Get metadata for FLabs
    flabs_service = setup_data["flabs_service"]
    if flabs_service is None:
        metadata = {}
        flabs_created_dt = last_updated_flabs or datetime.now(timezone.utc)
        flabs_changed = False
        logger.warning("Skipping FLabs metadata check; not logged in.")
    else:
        metadata_service: FlabsProjectionMetadataService = (
            FlabsProjectionMetadataService(flabs_service.session, logger)
        )
        metadata = metadata_service.fetch()
        logger.info(f"Metadata received: {metadata}")
        flabs_created_dt = _parse_flabs_created_date(metadata["created_date"])
        flabs_changed = (
            last_updated_flabs is None or flabs_created_dt > last_updated_flabs
        )

    # Get ETR update time
    etr_service = setup_data["etr_service"]
    response = etr_service.get(
        "https://establishtherun.com/draftkings-nba-projections/"
    )
    if not response:
        raise RuntimeError("Failed to retrieve ETR projections.")

    etr_parser: EtrParser = EtrParser()
    last_updated_on_etr: datetime | None = etr_parser.parse_projections_last_updated(
        response.text
    )
    if not last_updated_on_etr:
        logger.warning("Could not determine ETR update time. Proceeding with update.")
        last_updated_on_etr = datetime.now(timezone.utc)
    assert last_updated_on_etr is not None

    logger.info("ETR projections last updated: %s", last_updated_on_etr.isoformat())
    etr_changed = last_updated_etr is None or last_updated_on_etr > last_updated_etr

    setup_data.update(
        {
            "flabs_created_dt": flabs_created_dt,
            "flabs_changed": flabs_changed,
            "last_updated_on_etr": last_updated_on_etr,
            "etr_changed": etr_changed,
            "etr_response": response,
            "metadata": metadata,
        }
    )

    # Force update check
    if force_update:
        logger.info(
            "Force update triggered. Processing update regardless of timestamps."
        )
        return True
    elif not constraints_changed and not etr_changed and not flabs_changed:
        logger.info(
            "No new updates detected from ETR or FLabs and no ignored/required "
            "player changes detected. Exiting."
        )
        return False
    return True


def fetch_etr_data(
    setup_data: dict[str, Any],
) -> tuple[DictTable, DictTable, bool, datetime]:
    """Fetch or load cached ETR data."""
    logger = logging.getLogger(__name__)
    etr_changed = setup_data["etr_changed"]
    force_update = setup_data["force_update"]
    constraints_changed = setup_data["constraints_changed"]
    last_updated_on_etr = setup_data["last_updated_on_etr"]
    response = setup_data["etr_response"]

    parser = EtrParser()
    data_dict: DictTable = {}
    data_dict_all: DictTable = {}
    etr_data_available = False
    data_all_rows = parser.parse_etr_data(response.text, filter_slates=False)
    if data_all_rows:
        data_dict_all = EtrParser.list_to_dict(data_all_rows)

    if etr_changed or force_update or constraints_changed:
        data: Table = parser.parse_etr_data(response.text, filter_slates=True)
        if not data:
            logger.info(
                "ETR projections not available yet; continuing without ETR updates."
            )
        else:
            data_dict = EtrParser.list_to_dict(data)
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
                data_dict = EtrParser.list_to_dict(data)
                etr_data_available = True
                save_etr_player_data(data_dict)
            else:
                logger.info(
                    "ETR projections not available yet; continuing without ETR updates."
                )

    return data_dict, data_dict_all, etr_data_available, last_updated_on_etr


def fetch_flabs_data(setup_data: dict[str, Any]) -> tuple[ProjectionTable, datetime]:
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
        downloader: FlabsCSVDownloader = FlabsCSVDownloader(
            flabs_service.session, logger
        )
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
            logger.warning(
                "FLabs CSV cache missing; skipping FLabs projections update."
            )

    return flabs_dict, flabs_created_dt


def get_schedule_data(
    setup_data: dict[str, Any],
) -> tuple[dict[str, datetime], dict[str, str]]:
    """Get team tipoffs and matchups."""
    logger = logging.getLogger(__name__)
    last_updated_on_etr = setup_data["last_updated_on_etr"]
    eastern = ZoneInfo("America/New_York")
    slate_date: date = last_updated_on_etr.astimezone(eastern).date()

    team_tipoffs: dict[str, datetime] = get_team_tipoffs(slate_date, logger=logger)
    team_matchups: dict[str, str] = get_team_matchups(slate_date, logger=logger)
    return team_tipoffs, team_matchups


def enrich_with_schedule(
    data_dict: DictTable,
    flabs_dict: ProjectionTable,
    team_tipoffs: dict[str, datetime],
    team_matchups: dict[str, str],
) -> None:
    """Enrich data with schedule information."""
    enrich_records_with_schedule(data_dict, team_tipoffs, team_matchups)
    enrich_records_with_schedule(flabs_dict, team_tipoffs, team_matchups)


def write_etr_sheet(
    sheet: DfsSheetService,
    data_dict: DictTable,
    etr_changed: bool,
    force_update: bool,
    constraints_changed: bool,
) -> None:
    """Write ETR projections to sheet."""
    if not (etr_changed or force_update or constraints_changed):
        return

    values: SheetValues = [
        [
            "Team",
            "Name",
            "Position",
            "Salary",
            "Minutes",
            "DK Pts",
            "PTS/$1k",
            "DK Ceiling",
            "DK Own",
            "Game",
            "Tipoff (ET)",
        ]
    ]

    for name, player_data in data_dict.items():
        team = player_data.get("Team", "")
        position = player_data.get("DK Position", "")
        salary_str = player_data.get("DK Salary", "0").replace(",", "")
        salary = int(salary_str) if salary_str else 0

        if salary == 0:
            continue

        mins = to_float(player_data.get("Minutes", 0.0))
        dk_points = to_float(player_data.get("DK Points", 0.0))
        dk_ceiling = to_float(player_data.get("DK Ceiling", 0.0))
        dk_own = to_float(player_data.get("DK Own", 0.0))
        pts_per_dollar = round(dk_points / (salary / 1000), 2) if salary else 0.0
        game = player_data.get("Game", "")
        tipoff_et = player_data.get("Tipoff (ET)", "")

        values.append(
            [
                team,
                name,
                position,
                salary,
                mins,
                dk_points,
                pts_per_dollar,
                dk_ceiling,
                dk_own,
                game,
                tipoff_et,
            ]
        )

    # Sort by dk_own descending
    own_idx = values[0].index("DK Own")
    values = [values[0]] + sorted(values[1:], key=lambda x: x[own_idx], reverse=True)

    sheet.clear_sheet_range(
        SheetRanges.ETR_PROJECTIONS_BODY, sheet_name=SheetNames.ETR_PROJECTIONS
    )
    sheet.write_values_to_sheet_range(
        values, SheetRanges.ETR_PROJECTIONS_BODY, sheet_name=SheetNames.ETR_PROJECTIONS
    )
    sheet.add_last_updated_timestamp(
        sheet_name=SheetNames.ETR_PROJECTIONS, cell=SheetRanges.LAST_UPDATED_CELL
    )


def process_flabs_projections(
    flabs_dict: ProjectionTable,
    data_dict: DictTable,
    etr_all_dict: DictTable,
    etr_data_available: bool,
    team_tipoffs: dict[str, datetime],
    team_matchups: dict[str, str],
) -> ProjectionTable:
    """Process and enrich FLabs projections."""
    logger = logging.getLogger(__name__)
    if not flabs_dict:
        return {}

    if not etr_data_available:
        logger.warning(
            "Skipping FLabs enrichment because ETR projections are unavailable."
        )
        return {}

    logger.info("Enriching FLabs projections...")

    before = len(flabs_dict)
    flabs_dict = {
        name: rec
        for name, rec in flabs_dict.items()
        if to_float(rec.get("Minutes", 0.0)) > 0
        and to_float(rec.get("DK Points", 0.0)) > 0
    }
    logger.info(
        "FLabs: removed %d players with zero minutes/points before matching.",
        before - len(flabs_dict),
    )

    flabs_dict = resolve_flabs_names(
        flabs_dict,
        etr_all_dict,
        alias_path=ALIAS_FILE,
        unmatched_path=UNMATCHED_FILE,
        logger=logger,
    )

    main_teams = {str(rec.get("Team", "")).upper() for rec in data_dict.values()}

    for name, fl_player in flabs_dict.items():
        team = fl_player.get("Team", "").upper()
        minutes = fl_player.get("Minutes", 0.0)
        dk_points = fl_player.get("DK Points", 0.0)

        etr_rec = data_dict.get(name, etr_all_dict.get(name, {}))
        if not etr_rec:
            if team and team in main_teams:
                logger.warning(
                    "Player '%s' from FLabs not found in ETR data; "
                    "will be removed due to missing salary/position.",
                    name,
                )
            else:
                logger.debug(
                    "Player '%s' from FLabs not in ETR data; skipping for optimizer.",
                    name,
                )
        salary_str = normalize_salary_str(etr_rec.get("DK Salary", "0") or "0")
        salary = parse_salary_int_optional(salary_str)
        pos = etr_rec.get("DK Position", "")

        pts_per_k = round(dk_points / (salary / 1000), 2) if salary else 0.0

        flabs_dict[name].update(
            {
                "Team": team,
                "Name": name,
                "Position": pos,
                "DK Position": pos,
                "Minutes": minutes,
                "DK Points": dk_points,
                "DK Salary": salary_str,
                "PTS/$1k": pts_per_k,
            }
        )

    # Remove players with no salary
    before = len(flabs_dict)
    flabs_dict = {
        name: rec
        for name, rec in flabs_dict.items()
        if rec.get("DK Salary") not in ("0", 0, None, "")
    }
    logger.info(
        "FLabs: removed %d players with no salary.",
        before - len(flabs_dict),
    )

    enrich_records_with_schedule(flabs_dict, team_tipoffs, team_matchups)

    return flabs_dict


def write_flabs_sheet(sheet: DfsSheetService, flabs_dict: ProjectionTable) -> None:
    """Write FLabs projections to sheet."""
    logger = logging.getLogger(__name__)
    if not flabs_dict:
        return

    flabs_values: SheetValues = [
        [
            "Team",
            "Name",
            "Position",
            "Salary",
            "Minutes",
            "DK Pts",
            "PTS/$1k",
            "Game",
            "Tipoff (ET)",
        ]
    ]

    for name, rec in sorted(
        flabs_dict.items(), key=lambda x: x[1].get("DK Points", 0), reverse=True
    ):
        flabs_values.append(
            [
                rec.get("Team", ""),
                name,
                rec.get("Position", ""),
                rec.get("DK Salary", 0),
                rec.get("Minutes", 0.0),
                rec.get("DK Points", 0.0),
                rec.get("PTS/$1k", 0.0),
                rec.get("Game", ""),
                rec.get("Tipoff (ET)", ""),
            ]
        )

    sheet.clear_sheet_range(
        SheetRanges.FLABS_PROJECTIONS_BODY, sheet_name=SheetNames.FLABS_PROJECTIONS
    )
    sheet.write_values_to_sheet_range(
        flabs_values,
        SheetRanges.FLABS_PROJECTIONS_BODY,
        sheet_name=SheetNames.FLABS_PROJECTIONS,
    )
    sheet.add_last_updated_timestamp(
        sheet_name=SheetNames.FLABS_PROJECTIONS, cell=SheetRanges.LAST_UPDATED_CELL
    )
    logger.info("FLabs projections written to sheet 'FLabs Projections'.")
    save_projection_data("FL DK Points", flabs_dict)


def create_combined_projections(
    data_dict: DictTable, flabs_dict: ProjectionTable
) -> tuple[SheetValues, ProjectionTable]:
    """Create combined projections sheet data and dict."""
    combined_values: SheetValues = [
        [
            "Team",
            "Name",
            "DK Position",
            "Salary",
            "ETR DK Pts",
            "ETR Mins",
            "Flabs DK Pts",
            "Flabs Mins",
            "ETR PTS/$1k",
            "FLabs PTS/$1k",
            "DK Own",
            "Game",
            "Tipoff (ET)",
        ]
    ]
    combined_dict: ProjectionTable = {}

    for name, etr_rec in data_dict.items():
        fl_rec = flabs_dict.get(name, {})
        salary = get_salary_int(etr_rec)
        etr_points = get_metric_float(etr_rec, "DK Points", default=0.0)
        fl_points = get_metric_float(fl_rec, "DK Points", default=0.0)
        etr_pts_per_k = round(etr_points / (salary / 1000), 2) if salary else 0.0
        fl_pts_per_k = round(fl_points / (salary / 1000), 2) if salary else 0.0

        combined_values.append(
            [
                get_team(etr_rec),
                name,
                get_position(etr_rec),
                etr_rec.get("DK Salary", ""),
                etr_rec.get("DK Points", ""),
                etr_rec.get("Minutes", ""),
                fl_rec.get("DK Points", ""),
                fl_rec.get("Minutes", ""),
                etr_pts_per_k,
                fl_pts_per_k,
                etr_rec.get("DK Own", ""),
                etr_rec.get("Game", ""),
                etr_rec.get("Tipoff (ET)", ""),
            ]
        )

        # Create combined dict
        avg_points = (
            (etr_points + fl_points) / 2 if etr_points > 0 and fl_points > 0 else 0
        )
        if avg_points > 0:
            combined_dict[name] = etr_rec.copy()
            combined_dict[name]["Avg DK Points"] = avg_points

    # Sort by ETR DK Pts descending
    combined_values = [combined_values[0]] + sorted(
        combined_values[1:], key=lambda x: float(x[4] or 0), reverse=True
    )

    if combined_dict:
        save_projection_data("Averaged DK Points", combined_dict)

    return combined_values, combined_dict


def write_combined_sheet(sheet: DfsSheetService, combined_values: SheetValues) -> None:
    """Write combined projections to sheet."""
    logger = logging.getLogger(__name__)
    sheet.clear_sheet_range(
        SheetRanges.COMBINED_PROJECTIONS_BODY,
        sheet_name=SheetNames.COMBINED_PROJECTIONS,
    )
    sheet.write_values_to_sheet_range(
        combined_values,
        SheetRanges.COMBINED_PROJECTIONS_BODY,
        sheet_name=SheetNames.COMBINED_PROJECTIONS,
    )
    sheet.add_last_updated_timestamp(
        sheet_name=SheetNames.COMBINED_PROJECTIONS, cell=SheetRanges.LAST_UPDATED_CELL
    )
    logger.info("Combined projections written to sheet 'Combined Projections'.")


def _finalize_lineup_for_output(
    metric_key: str,
    lineup_result: LineupResult | None,
    delta_metric: str,
    player_source: ProjectionTable,
    team_tipoffs: dict[str, datetime],
    team_matchups: dict[str, str],
    logger: logging.Logger,
    eligibility_fallback: ProjectionTable | None = None,
) -> LineupResult | None:
    if not lineup_result or "Lineup" not in lineup_result:
        return None
    lineup_entries = lineup_result.get("Lineup", [])
    if not lineup_entries:
        return None

    eastern = ZoneInfo("America/New_York")
    for player in lineup_entries:
        tm = (player.get("Team") or "").upper()
        tip = team_tipoffs.get(tm)
        player["Game"] = team_matchups.get(tm, "")
        player["Tipoff (ET)"] = (
            tip.astimezone(eastern).strftime("%Y-%m-%d %H:%M") if tip else ""
        )
        player["TipoffUtc"] = tip.isoformat().replace("+00:00", "Z") if tip else ""
        player["TipoffSortKey"] = str(int(tip.timestamp())) if tip else ""

        base = player_source.get(player["Name"], {})
        if eligibility_fallback:
            base = eligibility_fallback.get(player["Name"], base)
        player["Eligible"] = (
            base.get("YPosition")
            or base.get("DK Position")
            or player.get("Position")
            or ""
        )

    for player in lineup_entries:
        if delta_metric in player:
            player[metric_key] = player.pop(delta_metric)

    total_key = "Total " + delta_metric
    if total_key in lineup_result:
        lineup_result["Total " + metric_key] = lineup_result.pop(total_key)

    lineup_result["Lineup"] = rebalance_for_late_swap(
        lineup_entries, team_tipoffs, logger=logger
    )
    return lineup_result


def optimize_lineups(
    data_dict: DictTable,
    combined_dict: ProjectionTable,
    flabs_dict: ProjectionTable,
    etr_data_available: bool,
    setup_data: dict[str, Any],
    team_tipoffs: dict[str, datetime],
    team_matchups: dict[str, str],
) -> OptimalLineups:
    """Run lineup optimizations."""
    logger = logging.getLogger(__name__)
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    scoring_metrics = []
    if etr_data_available:
        scoring_metrics.append("DK Points")
    if combined_dict:
        scoring_metrics.append("Avg DK Points")

    ignored_players = setup_data["ignored_players"]
    required_players = setup_data["required_players"]

    optimal_lineups: OptimalLineups = {}
    metric_labels = {
        "DK Points": "ETR DK Points",
        "Avg DK Points": "Averaged DK Points",
    }
    for metric in scoring_metrics:
        data = data_dict if metric == "DK Points" else combined_dict
        optimizer = Optimizer(
            data,
            constraints,
            scoring_metric=metric,
            ignored_players=ignored_players,
            required_players=required_players,
        )
        lineup = optimizer.get_optimal_lineup()
        logger.debug(f"Rebalancing {metric} lineup for late-swap flexibility...")
        finalized = _finalize_lineup_for_output(
            metric_labels[metric],
            lineup,
            metric,
            data,
            team_tipoffs=team_tipoffs,
            team_matchups=team_matchups,
            logger=logger,
            eligibility_fallback=data_dict if metric == "Avg DK Points" else None,
        )
        if finalized:
            optimal_lineups[metric_labels[metric]] = finalized

    if flabs_dict:
        flabs_optimizer = Optimizer(
            flabs_dict,
            constraints,
            scoring_metric="DK Points",
            ignored_players=ignored_players,
            required_players=required_players,
        )
        flabs_lineup = flabs_optimizer.get_optimal_lineup()
        logger.debug("Rebalancing FLABS lineup for late-swap flexibility...")
        finalized_flabs = _finalize_lineup_for_output(
            "FL DK Points",
            flabs_lineup,
            "DK Points",
            flabs_dict,
            team_tipoffs=team_tipoffs,
            team_matchups=team_matchups,
            logger=logger,
            eligibility_fallback=data_dict if etr_data_available else None,
        )
        if finalized_flabs:
            optimal_lineups["FL DK Points"] = finalized_flabs

    return optimal_lineups


def _dispatch_metric_notifications(
    metric: str,
    metric_changes: list[dict[str, Any]],
    notify_lineups: dict[str, bool],
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    bot: Discord,
    send_notifications: bool,
    logger: logging.Logger,
    no_change_message: str | None = None,
) -> None:
    if metric_changes:
        if notify_lineups.get(metric, True):
            notifications = generate_compact_change_notifications(
                metric_changes,
                required_players=required_players,
                ignored_players=ignored_players,
                constraint_conflicts=constraint_conflicts,
                etr_last_updated=etr_last_updated,
                flabs_last_updated=flabs_last_updated,
            )
            for notification in notifications:
                logger.info(notification)
                if send_notifications:
                    bot.send_message(notification)
                else:
                    logger.info(
                        "Notifications disabled; would send %s lineup update.", metric
                    )
        return
    if no_change_message and notify_lineups.get(metric, True):
        logger.info(no_change_message)


def handle_notifications_and_changes(
    optimal_lineups: OptimalLineups,
    bot: Discord,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_data_available: bool,
    combined_dict: ProjectionTable,
    notify_lineups: dict[str, bool],
    send_notifications: bool = False,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
) -> None:
    """Handle lineup changes and send notifications."""
    logger = logging.getLogger(__name__)
    if not optimal_lineups:
        logger.warning("No optimal lineups generated; skipping lineup processing.")
        return

    changes = process_lineups(optimal_lineups)
    changes_by_metric: dict[str, list[dict[str, Any]]] = {
        "ETR DK Points": [c for c in changes if c["metric"] == "ETR DK Points"],
        "FL DK Points": [c for c in changes if c["metric"] == "FL DK Points"],
        "Averaged DK Points": [
            c for c in changes if c["metric"] == "Averaged DK Points"
        ],
    }

    _dispatch_metric_notifications(
        metric="ETR DK Points",
        metric_changes=changes_by_metric["ETR DK Points"],
        notify_lineups=notify_lineups,
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        bot=bot,
        send_notifications=send_notifications,
        logger=logger,
        no_change_message=(
            "No changes detected in the optimized lineups for ETR DK Points."
            if etr_data_available
            else None
        ),
    )

    _dispatch_metric_notifications(
        metric="FL DK Points",
        metric_changes=changes_by_metric["FL DK Points"],
        notify_lineups=notify_lineups,
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        bot=bot,
        send_notifications=send_notifications,
        logger=logger,
    )

    averaged_changes = changes_by_metric["Averaged DK Points"]
    if averaged_changes:
        same_as_etr = False
        etr_lineup = optimal_lineups.get("ETR DK Points", {}).get("Lineup", [])
        averaged_lineup = optimal_lineups.get("Averaged DK Points", {}).get("Lineup", [])
        if etr_lineup and averaged_lineup:
            same_as_etr = lineups_effectively_same(etr_lineup, averaged_lineup)
        for change in averaged_changes:
            change["same_as_etr"] = same_as_etr

    _dispatch_metric_notifications(
        metric="Averaged DK Points",
        metric_changes=averaged_changes,
        notify_lineups=notify_lineups,
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        bot=bot,
        send_notifications=send_notifications,
        logger=logger,
        no_change_message=(
            "No changes detected in the optimized lineups for Averaged DK Points."
            if combined_dict
            else None
        ),
    )


def write_final_outputs(
    sheet: DfsSheetService,
    optimal_lineups: OptimalLineups,
    ignored_players: list[str],
    required_players: list[str],
) -> None:
    """Write final lineups and update sheet."""
    if optimal_lineups:
        sheet.write_lineups(
            optimal_lineups,
            sheet_name=SheetNames.ADAM_OPTO,
            starting_cell=SheetRanges.ADAM_OPTO_LINEUPS_START,
        )
        sheet.write_ignored_players(ignored_players)
        sheet.write_required_players(required_players)
        sheet.add_last_updated_timestamp(
            sheet_name=SheetNames.ADAM_OPTO, cell=SheetRanges.LAST_UPDATED_CELL
        )


def main(force_update: bool = False) -> None:
    logger = logging.getLogger(__name__)
    logger.info("Starting main function.")

    deps = PipelineDeps(
        setup_services_and_config=setup_services_and_config,
        check_update_conditions=check_update_conditions,
        fetch_etr_data=fetch_etr_data,
        fetch_flabs_data=fetch_flabs_data,
        get_schedule_data=get_schedule_data,
        enrich_with_schedule=enrich_with_schedule,
        write_etr_sheet=write_etr_sheet,
        process_flabs_projections=process_flabs_projections,
        write_flabs_sheet=write_flabs_sheet,
        create_combined_projections=create_combined_projections,
        write_combined_sheet=write_combined_sheet,
        optimize_lineups=optimize_lineups,
        handle_notifications_and_changes=handle_notifications_and_changes,
        write_final_outputs=write_final_outputs,
        write_last_updated=write_last_updated,
    )

    run_pipeline(deps, force_update=force_update, last_updated_file=LAST_UPDATED_FILE)


if __name__ == "__main__":
    setup_logging()
    logger = logging.getLogger(__name__)
    try:
        args: argparse.Namespace = parse_arguments()
        main(force_update=args.force_update)
    except Exception:
        logger.exception("Unhandled error in main.")
