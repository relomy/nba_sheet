import json
import logging
from datetime import datetime, timezone

from services.implementations.etr_service import EtrService
from services.implementations.etr_html_parser import EtrParser
from services.implementations.dfs_dk_sheet import DfsDkSheet
from services.implementations.optimizer import Optimizer

from services.logging_config import setup_logging
from services.file_handler import read_last_updated, write_last_updated

LAST_UPDATED_FILE = "last_updated.json"


def load_config():
    with open("config.json", "r") as file:
        return json.load(file)


def main():
    logger = logging.getLogger(__name__)
    config = load_config()
    logger.info("Starting main function.")
    username = config["username"]
    password = config["password"]
    spreadsheet_id = config["spreadsheet_id"]

    # Instantiate the service
    etr_service = EtrService(username, password)
    etr_service.login()

    # Fetch the ETR page
    response = etr_service.get(
        "https://establishtherun.com/draftkings-nba-projections/"
    )
    if not response:
        raise RuntimeError("Failed to retrieve ETR projections.")

    etr_parser = EtrParser()
    last_updated_on_etr = etr_parser.parse_projections_last_updated(response.text)
    if not last_updated_on_etr:
        # Log and proceed with update if parsing fails
        logger.warning("Could not determine ETR update time. Proceeding with update.")
        last_updated_on_etr = datetime.now(timezone.utc)

    # Compare with the stored last update time
    last_updated_stored = read_last_updated(LAST_UPDATED_FILE)
    logger.debug("Last updated time: %s", last_updated_stored)
    logger.debug("Last updated on ETR: %s", last_updated_on_etr)
    if last_updated_stored and last_updated_on_etr <= last_updated_stored:
        logger.info("No new updates detected from ETR. Skipping update.")
        return

    # Continue with processing as the data is updated
    logger.info("New ETR updates detected. Proceeding with processing.")
    write_last_updated(LAST_UPDATED_FILE, last_updated_on_etr)

    data_dict = {}
    injury_data_dict = {}
    if response:
        data = etr_parser.parse_etr_data(response.text)
        injury_data_dict = etr_parser.parse_injury_table(response.text)

        data_dict = etr_parser.list_to_dict(data)

        # Set up output values with headers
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

        # Populate values from data_dict
        for name, player_data in data_dict.items():
            slate = player_data.get("DK Slate", "")

            if slate != "MAIN":
                continue

            team = player_data.get("Team", "")
            position = player_data.get("DK Position", "")
            salary_str = player_data.get("DK Salary", "0").replace(",", "")
            salary = int(salary_str) if salary_str else 0

            if salary == 0:
                continue

            mins = player_data.get("Minutes", 0)
            dk_points = float(player_data.get("DK Points", 0.0))
            dk_floor = float(player_data.get("DKFloor", 0.0))
            dk_ceiling = float(player_data.get("DK Ceiling", 0.0))
            dk_own = player_data.get("DK Own", "")
            eligible_positions = player_data.get("YPosition", "")
            pts_per_dollar = dk_points / (salary / 1000) if salary else 0.0

            values.append(
                [
                    team,
                    name,
                    position,
                    salary,
                    eligible_positions,
                    mins,
                    dk_points,
                    pts_per_dollar,
                    dk_floor,
                    dk_ceiling,
                    dk_own,
                ]
            )

        # Write to Google Sheet
        # no parameter = prod, 1Y0bHymUOnoiHszkZpN4DL8ctFD3WboLVcErJ6AsNY2A = dev
        sheet = DfsDkSheet(
            spreadsheet_id="1Y0bHymUOnoiHszkZpN4DL8ctFD3WboLVcErJ6AsNY2A"
        )
        sheet.clear_sheet_range("A3:Z999")
        sheet.write_values_to_sheet_range(values, "A3:Z999")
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
        # scoring_metrics = ["DK Points"]
        lineups = []

        # Store lineups by scoring metric
        optimal_lineups = {}
        for metric in scoring_metrics:
            optimizer = Optimizer(
                data_dict,
                constraints,
                scoring_metric=metric,
                ignored_players=ignored_players,
                required_players=required_players,
            )
            optimal_lineups[metric] = optimizer.get_optimal_lineup()

        # Write all lineups starting from A3
        sheet.write_lineups(optimal_lineups, sheet_name="AdamOpto", starting_cell="A3")

        # Write the ignored players to a specified range
        sheet.write_ignored_players(ignored_players)
        sheet.write_required_players(required_players)

        sheet.add_last_updated_timestamp(sheet_name="AdamOpto", cell="A1")

        for lineup in lineups:
            print_lineup(lineup)


def print_lineup(optimal_lineup):
    # Define the position order for sorting
    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]

    # Extract and sort the lineup based on the defined position order
    sorted_lineup = sorted(
        optimal_lineup["Lineup"], key=lambda x: position_order.index(x["Position"])
    )

    # Print the lineup in the specified order
    print("Optimal Lineup:")
    for player in sorted_lineup:
        player_info = ", ".join(f"{key}: {value}" for key, value in player.items())
        print(player_info)

    # Print the total points and salary
    for key, value in optimal_lineup.items():
        if key != "Lineup":  # Exclude the actual lineup list
            print(f"{key}: {value}")


if __name__ == "__main__":
    setup_logging()
    main()
