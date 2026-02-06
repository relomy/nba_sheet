import logging
from typing import Any

from services.google_sheets_service import Sheet
from services.sheet_config import SheetNames, SheetRanges


class DfsDkSheet(Sheet):
    """Google Sheets helper for DraftKings lineup operations."""
    def __init__(
        self,
        spreadsheet_id: str = "18F1MiKpVvUXiywjn8NL2dpPkBxDVGLW3CFL0QdLq-0w",
        logger: logging.Logger | None = None,
    ) -> None:
        self.spreadsheet_id = spreadsheet_id
        super().__init__(self.spreadsheet_id, logger)

    def get_ignored_players(
        self,
        sheet_name: str = SheetNames.ADAM_OPTO,
        cell_range: str = SheetRanges.IGNORED_READ_RANGE,
    ) -> list[str]:
        """Retrieve a list of player names to ignore from Google Sheets."""

        # Read values from the specified range
        ignored_values = self.get_values_from_range(
            sheet_name=sheet_name, cell_range=cell_range
        )

        # Flatten the list and return a one-dimensional list of player names
        return [row[0] for row in ignored_values if row]

    def get_required_players(
        self,
        sheet_name: str = SheetNames.ADAM_OPTO,
        cell_range: str = SheetRanges.REQUIRED_READ_RANGE,
    ) -> list[str]:
        """Retrieve a list of player names to require from Google Sheets."""

        # Read values from the specified range
        required_values = self.get_values_from_range(
            sheet_name=sheet_name, cell_range=cell_range
        )

        # Flatten the list and return a one-dimensional list of player names
        return [row[0] for row in required_values if row]

    def _write_player_list(
        self,
        players_info: list[str],
        sheet_name: str,
        starting_cell: str,
        clear_start_cell: str,
        num_rows: int,
    ) -> None:
        """Shared writer for ignored/required player columns."""
        self.clear_players(num_rows, sheet_name, clear_start_cell)

        values = [["Name"]]
        for player in players_info:
            values.append([player])

        self.write_values_to_sheet_range(
            values, cell_range=starting_cell, sheet_name=sheet_name
        )

    def write_ignored_players(
        self,
        ignored_players_info: list[str],
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.IGNORED_WRITE_START,
    ) -> None:
        """Write ignored players to a specified cell range in Google Sheets."""

        self._write_player_list(
            ignored_players_info,
            sheet_name,
            starting_cell,
            SheetRanges.IGNORED_CLEAR_START,
            SheetRanges.PLAYER_LIST_ROWS,
        )

    def write_required_players(
        self,
        required_players_info: list[str],
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.REQUIRED_WRITE_START,
    ) -> None:
        """Write required players to a specified cell range in Google Sheets."""

        self._write_player_list(
            required_players_info,
            sheet_name,
            starting_cell,
            SheetRanges.REQUIRED_CLEAR_START,
            SheetRanges.PLAYER_LIST_ROWS,
        )

    def clear_players(self, num_rows: int, sheet_name: str, starting_cell: str) -> None:
        # Extract the column letter and starting row number from starting_cell
        column_letter = "".join([char for char in starting_cell if char.isalpha()])
        start_row = int("".join([char for char in starting_cell if char.isdigit()]))

        # Calculate the end row based on the number of rows to clear
        end_row = start_row + num_rows - 1  # Subtract 1 to include the starting row

        # Construct the full range to clear
        cell_range = f"{column_letter}{start_row}:{column_letter}{end_row}"

        self.clear_sheet_range(cell_range=cell_range, sheet_name=sheet_name)

    def clear_ignored_players(
        self,
        num_rows: int = SheetRanges.PLAYER_LIST_ROWS,
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.IGNORED_CLEAR_START,
    ):
        self.clear_players(num_rows, sheet_name, starting_cell)

    def clear_required_players(
        self,
        num_rows: int = SheetRanges.PLAYER_LIST_ROWS,
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.REQUIRED_CLEAR_START,
    ):
        self.clear_players(num_rows, sheet_name, starting_cell)

    def build_lineup_values(
        self, optimal_lineups: dict[str, dict[str, Any]]
    ) -> list[list[Any]]:
        """Build values for multiple lineups, each with a separate header for scoring metrics."""
        values = []

        # Define the position order for sorting
        position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]

        # Build lineup values for each optimal lineup
        for scoring_metric, optimal_lineup in optimal_lineups.items():
            # Define headers with the current scoring metric
            headers = [
                "Name",
                "Position",
                "Team",
                "Salary",
                scoring_metric,
                "Game",
                "Tipoff (ET)",
            ]
            values.append(headers)

            # Sort the lineup based on the defined position order
            sorted_lineup = sorted(
                optimal_lineup["Lineup"],
                key=lambda x: position_order.index(x["Position"]),
            )

            # Append each player's details in a single row
            for player in sorted_lineup:
                player_row = [
                    player["Name"],
                    player["Position"],
                    player["Team"],
                    player["Salary"],
                    player.get(scoring_metric, ""),  # Dynamic scoring metric
                    player.get("Game", ""),
                    player.get("Tipoff (ET)", ""),
                ]
                values.append(player_row)

            # Append total points and total salary rows
            # extras = []
            # for key, value in optimal_lineup.items():
            #     if key != "Lineup":  # Exclude the lineup list itself
            #         extras.append(value)

            values.append(
                [
                    "Total",
                    "",
                    "",
                    optimal_lineup["Total Salary"],
                    optimal_lineup["Total " + scoring_metric],
                    "",
                    "",
                ]
            )

            # Add a blank row to separate lineups visually
            values.append([])

        return values

    def write_lineups(
        self,
        optimal_lineups: dict[str, dict[str, Any]],
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.ADAM_OPTO_LINEUPS_DEFAULT,
    ) -> None:
        """Write multiple lineups with headers to a specified cell range in Google Sheets."""

        # Use build_lineup_values to structure the lineup values for Google Sheets
        values = self.build_lineup_values(optimal_lineups)

        # Write the values to the specified sheet and range
        self.write_values_to_sheet_range(values, starting_cell, sheet_name=sheet_name)
