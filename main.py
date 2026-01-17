from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date, datetime, timezone
from typing import Any, cast
from zoneinfo import ZoneInfo

from bot.discord import Discord
from services.file_handler import read_last_updated, write_last_updated
from services.implementations.dfs_dk_sheet import DfsDkSheet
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
from services.lineup_comparison_handler import generate_change_summary
from services.lineup_handler import process_lineups
from services.logging_config import setup_logging
from services.player_deltas_service import (
    load_etr_player_data,
    save_etr_player_data,
    save_projection_data,
    update_and_get_player_deltas,
)
from utils import to_float, to_int

LAST_UPDATED_FILE = "last_updated.json"
FLABS_CSV_CACHE = "flabs_projections.csv"
ETR_CACHE_FILE = "etr_player_data.json"
ETR_CACHE_MAX_AGE_SECONDS = 3600

Config = dict[str, Any]
ProjectionRecord = dict[str, Any]
ProjectionTable = dict[str, ProjectionRecord]
SheetValues = list[list[Any]]
LineupEntry = dict[str, Any]
LineupResult = dict[str, Any]
OptimalLineups = dict[str, LineupResult]


def write_optimized_lineups_to_sheet(
    sheet: DfsDkSheet, optimal_lineups: OptimalLineups
) -> None:
    values: SheetValues = [
        [
            "Metric",
            "Name",
            "Position",
            "Salary",
            "Points",
            "Minutes",
            "Delta Points",
            "Delta Minutes",
            "Game",
            "Tipoff (ET)",
        ]
    ]
    for metric in ["ETR DK Points", "FL DK Points", "Averaged DK Points"]:
        lineup_data = optimal_lineups.get(metric)
        if not lineup_data:
            continue
        lineup = lineup_data.get("Lineup", [])
        for player in lineup:
            values.append(
                [
                    metric,
                    player.get("Name", ""),
                    player.get("Position", ""),
                    player.get("Salary", ""),
                    player.get(metric, ""),
                    player.get("Minutes", ""),
                    player.get("delta_points", ""),
                    player.get("delta_minutes", ""),
                    player.get("Game", ""),
                    player.get("Tipoff (ET)", ""),
                ]
            )
    sheet.clear_sheet_range("A1:J999", sheet_name="AdamOpto")
    sheet.write_values_to_sheet_range(values, "A1:J999", sheet_name="AdamOpto")
    sheet.add_last_updated_timestamp(sheet_name="AdamOpto", cell="A1")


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


def main(force_update: bool = False) -> None:
    logger = logging.getLogger(__name__)
    config: Config = load_config()
    logger.info("Starting main function.")

    # load configuration
    etr_username: str = config["etr_username"]
    etr_password: str = config["etr_password"]
    flabs_username: str = config["flabs_username"]
    flabs_password: str = config["flabs_password"]

    spreadsheet_id: str = config["spreadsheet_id"]

    sheet: DfsDkSheet = DfsDkSheet(spreadsheet_id=spreadsheet_id)

    # discord bot
    webhook = config["discord_webhook"]
    bot = Discord(webhook)

    last_updated = read_last_updated(LAST_UPDATED_FILE)
    last_updated_etr = last_updated.get("etr_last_updated")
    last_updated_flabs = last_updated.get("flabs_last_updated")

    required_players: list[str] = sheet.get_required_players()

    # instantiate services
    flabs_service: FlabsService = FlabsService(flabs_username, flabs_password)
    flabs_service.login()

    if not flabs_service.is_logged_in:
        logger.error("FantasyLabs Login failed.")
        return

    logger.info("Successfully logged into FantasyLabs!")

    # 2) GET METADATA (contains CreatedDate + path)
    metadata_service: FlabsProjectionMetadataService = FlabsProjectionMetadataService(
        flabs_service.session, logger
    )
    metadata: dict[str, Any] = metadata_service.fetch()

    logger.info(f"Metadata received: {metadata}")

    flabs_created_dt = _parse_flabs_created_date(metadata["created_date"])
    flabs_changed = last_updated_flabs is None or flabs_created_dt > last_updated_flabs

    etr_service: EtrService = EtrService(etr_username, etr_password)
    etr_service.login()

    # fetch ETR page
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
        # log and proceed with update if parsing fails
        logger.warning("Could not determine ETR update time. Proceeding with update.")
        last_updated_on_etr = datetime.now(timezone.utc)
    assert last_updated_on_etr is not None

    etr_changed = last_updated_etr is None or last_updated_on_etr > last_updated_etr

    # get slate date in ET
    eastern = ZoneInfo("America/New_York")
    slate_date: date = last_updated_on_etr.astimezone(eastern).date()

    # force update check: Always proceed if force_update is True
    if force_update:
        logger.info(
            "Force update triggered. Processing update regardless of timestamps."
        )
    elif not required_players and not etr_changed and not flabs_changed:
        logger.info(
            "No new updates detected from ETR or FLabs and no required players specified. Exiting."
        )
        return

    flabs_dict: ProjectionTable = {}
    csv_bytes: bytes | None = None
    if flabs_changed or force_update:
        downloader: FlabsCSVDownloader = FlabsCSVDownloader(
            flabs_service.session, logger
        )
        csv_bytes = downloader.download(metadata, save_to=FLABS_CSV_CACHE)
        logger.info(f"Downloaded CSV: {len(csv_bytes)} bytes")
    else:
        if os.path.exists(FLABS_CSV_CACHE):
            with open(FLABS_CSV_CACHE, "rb") as file:
                csv_bytes = file.read()
            logger.info("Using cached FLabs CSV: %s", FLABS_CSV_CACHE)
        else:
            logger.warning(
                "FLabs CSV cache missing; skipping FLabs projections update."
            )

    if csv_bytes:
        flabs_parser: FlabsParser = FlabsParser(logger)
        csv_rows: list[dict[str, str]] = flabs_parser.read_csv_bytes(
            csv_bytes
        )  # your existing CSV helper
        flabs_dict = flabs_parser.parse(csv_rows)

    data_dict: DictTable = {}
    etr_data_available = False
    if etr_changed or force_update or required_players:
        data: Table = etr_parser.parse_etr_data(response.text)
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
            data = etr_parser.parse_etr_data(response.text)
            if data:
                data_dict = EtrParser.list_to_dict(data)
                etr_data_available = True
                save_etr_player_data(data_dict)
            else:
                logger.info(
                    "ETR projections not available yet; continuing without ETR updates."
                )

    # schedule enrichment (tipoffs + matchups)
    team_tipoffs: dict[str, datetime] = get_team_tipoffs(
        slate_date, logger=logger
    )  # {TEAM: datetime UTC}
    team_matchups: dict[str, str] = get_team_matchups(
        slate_date, logger=logger
    )  # {TEAM: 'AWY@HOME'}

    def _fmt_et(dt_utc: datetime | None) -> str:
        try:
            return dt_utc.astimezone(eastern).strftime("%Y-%m-%d %H:%M")
        except Exception:
            return ""

    if etr_data_available:
        for rec in data_dict.values():
            tm = (rec.get("Team") or "").upper()
            tip = team_tipoffs.get(tm)
            rec["Game"] = team_matchups.get(tm, "")
            rec["Tipoff (ET)"] = _fmt_et(tip) if tip else ""
            rec["TipoffUtc"] = tip.isoformat().replace("+00:00", "Z") if tip else ""
            rec["TipoffSortKey"] = str(int(tip.timestamp())) if tip else ""

    if etr_data_available and (etr_changed or force_update or required_players):
        # set up output values with headers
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

        # filter out players not in the "MAIN" slate
        data_dict = {name: player_data for name, player_data in data_dict.items()}

        # populate values from data_dict
        for name, player_data in data_dict.items():
            team = player_data.get("Team", "")
            position = player_data.get("DK Position", "")
            salary_str = player_data.get("DK Salary", "0").replace(",", "")
            salary = int(salary_str) if salary_str else 0

            if salary == 0:
                continue

            mins = to_int(player_data.get("Minutes", 0))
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

        # sort by dk_own descending
        own_idx = values[0].index("DK Own")
        values = [values[0]] + sorted(
            values[1:], key=lambda x: x[own_idx], reverse=True
        )

        # write to google sheet
        sheet.clear_sheet_range("A3:K999", sheet_name="ETR Projections")
        sheet.write_values_to_sheet_range(
            values, "A3:K999", sheet_name="ETR Projections"
        )
        sheet.add_last_updated_timestamp(sheet_name="ETR Projections", cell="A1")

    # ------------------------------------------------------------
    # ========== FANTASYLABS PROJECTIONS (ENRICHED) ==============
    # ------------------------------------------------------------

    if flabs_dict and not etr_data_available:
        logger.warning(
            "Skipping FLabs enrichment because ETR projections are unavailable."
        )
        flabs_dict = {}
    elif flabs_dict:
        logger.info("Enriching FLabs projections...")

        for name, fl_player in flabs_dict.items():
            team = fl_player.get("Team", "").upper()
            minutes = fl_player.get("Minutes", 0.0)
            dk_points = fl_player.get("DK Points", 0.0)

            # Salary from ETR if available
            etr_rec = data_dict.get(name, {})
            if not etr_rec:
                logger.warning(
                    f"Player '{name}' from FLabs not found in ETR data; will be removed due to missing salary/position."
                )
            salary_str = etr_rec.get("DK Salary", "0") or "0"
            salary = int(str(salary_str).replace(",", "")) if salary_str else 0

            pos = etr_rec.get("DK Position", "")

            # Schedule information
            tip = team_tipoffs.get(team)
            game = team_matchups.get(team, "")

            def fmt_et(dt: datetime | None) -> str:
                if not dt:
                    return ""
                return dt.astimezone(eastern).strftime("%Y-%m-%d %H:%M")

            tipoff_et = fmt_et(tip)
            tipoff_utc = tip.isoformat().replace("+00:00", "Z") if tip else ""
            tipoff_sort = str(int(tip.timestamp())) if tip else ""

            # Derived metric
            pts_per_k = round(dk_points / (salary / 1000), 2) if salary else 0.0

            # NOW UPDATE flabs_dict IN-PLACE
            flabs_dict[name].update(
                {
                    "Team": team,
                    "Name": name,
                    "Position": pos,
                    "DK Position": pos,  # Add DK Position for optimizer
                    "Minutes": minutes,
                    "DK Points": dk_points,
                    "DK Salary": salary_str,
                    "PTS/$1k": pts_per_k,
                    "Game": game,
                    "Tipoff (ET)": tipoff_et,
                    "TipoffUtc": tipoff_utc,
                    "TipoffSortKey": tipoff_sort,
                }
            )

        # Remove players with no salary
        before = len(flabs_dict)
        flabs_dict = {
            name: rec
            for name, rec in flabs_dict.items()
            if rec.get("DK Salary") not in ("0", 0, None, "")
        }
        after = len(flabs_dict)

        logger.info(f"FLabs: removed {before - after} players with no salary.")

        # Build FLabs sheet rows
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

        # Sort by DK Points DESC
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

        # Write FLabs sheet
        sheet.clear_sheet_range("A3:K999", sheet_name="FLabs Projections")
        sheet.write_values_to_sheet_range(
            flabs_values, "A3:K999", sheet_name="FLabs Projections"
        )
        sheet.add_last_updated_timestamp(sheet_name="FLabs Projections", cell="A1")

        logger.info("FLabs projections written to sheet 'FLabs Projections'.")
        save_projection_data("FL DK Points", flabs_dict)

    combined_dict: ProjectionTable = {}
    if etr_data_available and flabs_dict:
        # Build Combined Projections sheet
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
        for name, etr_rec in data_dict.items():
            fl_rec = flabs_dict.get(name, {})
            salary_str = etr_rec.get("DK Salary", "0")
            salary = int(salary_str.replace(",", "")) if salary_str else 0
            etr_points = to_float(etr_rec.get("DK Points", 0.0))
            fl_points = to_float(fl_rec.get("DK Points", 0.0))
            etr_pts_per_k = round(etr_points / (salary / 1000), 2) if salary else 0.0
            fl_pts_per_k = round(fl_points / (salary / 1000), 2) if salary else 0.0
            combined_values.append(
                [
                    etr_rec.get("Team", ""),
                    name,
                    etr_rec.get("DK Position", ""),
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
        # Sort by ETR DK Pts descending
        combined_values = [combined_values[0]] + sorted(
            combined_values[1:], key=lambda x: float(x[4] or 0), reverse=True
        )
        # Write Combined sheet
        sheet.clear_sheet_range("A3:M999", sheet_name="Combined Projections")
        sheet.write_values_to_sheet_range(
            combined_values, "A3:M999", sheet_name="Combined Projections"
        )
        sheet.add_last_updated_timestamp(sheet_name="Combined Projections", cell="A1")
        logger.info("Combined projections written to sheet 'Combined Projections'.")

        # Create combined dict for averaged metric
        for name, etr_player in data_dict.items():
            etr_points = to_float(etr_player.get("DK Points", 0.0))
            fl_points = to_float(flabs_dict.get(name, {}).get("DK Points", 0.0))
            avg_points = (
                (etr_points + fl_points) / 2 if etr_points > 0 and fl_points > 0 else 0
            )
            if avg_points > 0:
                combined_dict[name] = etr_player.copy()
                combined_dict[name]["Avg DK Points"] = avg_points
        if combined_dict:
            save_projection_data("Averaged DK Points", combined_dict)
    else:
        logger.warning(
            "Skipping combined projections because ETR or FLabs data is unavailable."
        )

    constraints: dict[str, int] = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }

    scoring_metrics: list[str] = []
    if etr_data_available:
        scoring_metrics.append("DK Points")
    if combined_dict:
        scoring_metrics.append("Avg DK Points")
    ignored_players: list[str] = sheet.get_ignored_players()

    def finalize_lineup(
        metric_key: str,
        lineup_result: LineupResult | None,
        delta_metric: str,
        player_source: ProjectionTable,
        eligibility_fallback: ProjectionTable | None = None,
    ) -> LineupResult | None:
        """Attach deltas/schedule info and rebalance a lineup result."""
        if not lineup_result or "Lineup" not in lineup_result:
            logger.warning("No lineup generated for metric '%s'.", metric_key)
            return None

        lineup_entries: list[LineupEntry] = lineup_result.get("Lineup", [])
        if not lineup_entries:
            logger.warning("Empty lineup returned for metric '%s'.", metric_key)
            return None

        player_deltas: dict[str, Any] = update_and_get_player_deltas(
            lineup_entries, delta_metric
        )
        for player in lineup_entries:
            delta = player_deltas.get(player["Name"])
            player["delta_points"] = delta.points if delta else ""
            player["delta_minutes"] = delta.minutes if delta else ""

            tm = (player.get("Team") or "").upper()
            tip = team_tipoffs.get(tm)
            player["Game"] = team_matchups.get(tm, "")
            player["Tipoff (ET)"] = _fmt_et(tip) if tip else ""
            player["TipoffUtc"] = tip.isoformat().replace("+00:00", "Z") if tip else ""
            player["TipoffSortKey"] = str(int(tip.timestamp())) if tip else ""

            base = player_source.get(player["Name"], {})
            if eligibility_fallback:
                base = eligibility_fallback.get(player["Name"], base)
            eligible = (
                base.get("YPosition")
                or base.get("DK Position")
                or player.get("Position")
                or ""
            )
            player["Eligible"] = eligible

        # Rename the points key to match the metric_key
        for player in lineup_entries:
            if delta_metric in player:
                player[metric_key] = player.pop(delta_metric)

        # Rename the total key
        if "Total " + delta_metric in lineup_result:
            lineup_result["Total " + metric_key] = lineup_result.pop(
                "Total " + delta_metric
            )

        lineup_result["Lineup"] = rebalance_for_late_swap(
            lineup_entries, team_tipoffs, logger=logger
        )
        return lineup_result

    optimal_lineups: OptimalLineups = {}
    metric_labels: dict[str, str] = {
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
        finalized = finalize_lineup(
            metric_labels[metric],
            lineup,
            metric,
            data,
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
        finalized_flabs = finalize_lineup(
            "FL DK Points",
            flabs_lineup,
            "DK Points",
            flabs_dict,
            eligibility_fallback=data_dict if etr_data_available else None,
        )
        if finalized_flabs:
            optimal_lineups["FL DK Points"] = finalized_flabs

    if optimal_lineups:
        changes: list[dict[str, Any]] = process_lineups(optimal_lineups)
        etr_dk_points_changes: list[dict[str, Any]] = [
            c for c in changes if c["metric"] == "ETR DK Points"
        ]

        if etr_dk_points_changes:
            notification: str = generate_change_summary(
                etr_dk_points_changes, required_players=required_players
            )
            logger.info(notification)
            bot.send_message(notification)
        elif etr_data_available:
            logger.info(
                "No changes detected in the optimized lineups for ETR DK Points."
            )

        averaged_dk_points_changes: list[dict[str, Any]] = [
            c for c in changes if c["metric"] == "Averaged DK Points"
        ]

        if averaged_dk_points_changes:
            notification: str = generate_change_summary(
                averaged_dk_points_changes, required_players=required_players
            )
            logger.info(notification)
            bot.send_message(notification)
        elif combined_dict:
            logger.info(
                "No changes detected in the optimized lineups for Averaged DK Points."
            )

        sheet.write_lineups(optimal_lineups, sheet_name="AdamOpto", starting_cell="A3")
        sheet.write_ignored_players(ignored_players)
        sheet.write_required_players(required_players)
        sheet.add_last_updated_timestamp(sheet_name="AdamOpto", cell="A1")
    else:
        logger.warning("No optimal lineups generated; skipping lineup processing.")

    write_last_updated(
        LAST_UPDATED_FILE,
        etr_last_updated=last_updated_on_etr,
        flabs_last_updated=flabs_created_dt,
    )


if __name__ == "__main__":
    setup_logging()
    args: argparse.Namespace = parse_arguments()
    main(force_update=args.force_update)
