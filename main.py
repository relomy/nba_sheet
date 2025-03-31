import argparse
import json
import logging
from datetime import datetime, timezone

from bot.discord import Discord
from services.file_handler import read_last_updated, write_last_updated
from services.implementations.dfs_dk_sheet import DfsDkSheet
from services.implementations.etr_html_parser import EtrParser
from services.implementations.etr_service import EtrService
from services.implementations.optimizer import Optimizer
from services.lineup_comparison_handler import generate_change_summary
from services.lineup_handler import process_lineups
from services.logging_config import setup_logging
from services.player_deltas_service import (
    save_etr_player_data,
    update_and_get_player_deltas,
)

LAST_UPDATED_FILE = "last_updated.json"


def load_config():
    with open("config.json", "r", encoding="utf-8") as file:
        return json.load(file)


def parse_arguments():
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description="Run the ETR lineup updater.")
    parser.add_argument(
        "-f",
        "--force-update",
        action="store_true",
        help="Force an update even if ETR last updated is the same.",
    )
    return parser.parse_args()


def main(force_update=False):
    logger = logging.getLogger(__name__)
    config = load_config()
    logger.info("Starting main function.")

    # load configuration
    username = config["username"]
    password = config["password"]
    spreadsheet_id = config["spreadsheet_id"]

    # discord bot
    webhook = config["discord_webhook"]
    bot = Discord(webhook)

    # instantiate services
    etr_service = EtrService(username, password)
    etr_service.login()
    sheet = DfsDkSheet(spreadsheet_id=spreadsheet_id)

    # fetch ETR page
    response = etr_service.get(
        "https://establishtherun.com/draftkings-nba-projections/"
    )
    if not response:
        raise RuntimeError("Failed to retrieve ETR projections.")

    etr_parser = EtrParser()
    last_updated_on_etr = etr_parser.parse_projections_last_updated(response.text)
    if not last_updated_on_etr:
        # log and proceed with update if parsing fails
        logger.warning("Could not determine ETR update time. Proceeding with update.")
        last_updated_on_etr = datetime.now(timezone.utc)

    # Force update check: Always proceed if force_update is True
    if force_update:
        logger.info(
            "Force update triggered. Processing update regardless of ETR timestamp."
        )
    else:
        # Fetch required players from the Google Sheet
        required_players = sheet.get_required_players()

        # Compare with the stored last update time
        last_updated_stored = read_last_updated(LAST_UPDATED_FILE)
        logger.debug("Last updated time: %s", last_updated_stored)
        logger.debug("Last updated on ETR: %s", last_updated_on_etr)

        # Exit early ONLY if there is NO new ETR update AND no new required players
        if (
            last_updated_stored
            and last_updated_on_etr <= last_updated_stored
            and not required_players
        ):
            logger.info(
                "No new updates detected from ETR and no required players specified. Exiting."
            )
            return

    # Continue with processing as the data is updated
    logger.info("New ETR updates detected. Proceeding with processing.")
    write_last_updated(LAST_UPDATED_FILE, last_updated_on_etr)

    if not response:
        raise RuntimeError("Failed to retrieve ETR projections.")

    data = etr_parser.parse_etr_data(response.text)
    injury_data_dict = etr_parser.parse_injury_table(response.text)

    data_dict = etr_parser.list_to_dict(data)
    save_etr_player_data(data_dict)  # save full ETR data for delta tracking

    # filter only MAIN slate
    data_dict = {
        name: p for name, p in data_dict.items() if p.get("DK Slate") == "MAIN"
    }

    values = [
        [
            "Team",
            "Name",
            "Position",
            "Salary",
            "Eligible Pos",
            "Minutes",
            "DK Pts",
            "PTS/$1k",
            "DK Floor",
            "DK Ceiling",
            "DK Own",
        ]
    ]

    for name, player_data in data_dict.items():
        team = player_data.get("Team", "")
        position = player_data.get("DK Position", "")
        salary_str = player_data.get("DK Salary", "0").replace(",", "")
        salary = int(salary_str) if salary_str else 0

        if salary == 0:
            continue

        mins = player_data.get("Minutes", 0)
        dk_pts = float(player_data.get("DK Points", 0.0))
        dk_floor = float(player_data.get("DKFloor", 0.0))
        dk_ceil = float(player_data.get("DK Ceiling", 0.0))
        dk_own = float(player_data.get("DK Own", 0.0))
        eligible_positions = player_data.get("YPosition", "")
        pts_per_k = dk_pts / (salary / 1000) if salary else 0.0

        values.append(
            [
                team,
                name,
                position,
                salary,
                eligible_positions,
                mins,
                dk_pts,
                pts_per_k,
                dk_floor,
                dk_ceil,
                dk_own,
            ]
        )

    # sort by dk_own descending
    own_idx = values[0].index("DK Own")
    values = [values[0]] + sorted(values[1:], key=lambda x: x[own_idx], reverse=True)

    # write to google sheet
    sheet.clear_sheet_range("A3:K999")
    sheet.write_values_to_sheet_range(values, "A3:K999")
    sheet.add_last_updated_timestamp(cell="A1")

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

    scoring_metrics = ["DK Points", "DKFloor", "DK Ceiling"]
    ignored_players = sheet.get_ignored_players()
    required_players = sheet.get_required_players()

    # store lineups by scoring metric
    optimal_lineups = {}
    for metric in scoring_metrics:
        optimizer = Optimizer(
            data_dict,
            constraints,
            scoring_metric=metric,
            ignored_players=ignored_players,
            required_players=required_players,
        )
        lineup = optimizer.get_optimal_lineup()

        # Compute and attach deltas
        player_deltas = update_and_get_player_deltas(lineup["Lineup"], metric)
        for player in lineup["Lineup"]:
            delta = player_deltas.get(player["Name"])
            player["delta_points"] = delta.points if delta else ""
            player["delta_minutes"] = delta.minutes if delta else ""

        optimal_lineups[metric] = lineup

    changes = process_lineups(optimal_lineups)
    dk_points_changes = [c for c in changes if c["metric"] == "DK Points"]

    if dk_points_changes:
        notification = generate_change_summary(
            dk_points_changes, required_players=required_players
        )
        logger.info(notification)
        # bot.send_message(notification)
    else:
        logger.info("No changes detected in the optimized lineups for DK Points.")

    # write lineups to sheets
    sheet.write_lineups(optimal_lineups, sheet_name="AdamOpto", starting_cell="A3")

    # write ignored/required players
    sheet.write_ignored_players(ignored_players)
    sheet.write_required_players(required_players)

    # write last updated
    sheet.add_last_updated_timestamp(sheet_name="AdamOpto", cell="A1")


if __name__ == "__main__":
    setup_logging()
    args = parse_arguments()
    main(force_update=args.force_update)
