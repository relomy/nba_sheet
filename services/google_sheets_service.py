import logging
from datetime import datetime
from os import path
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build


class Sheet:
    """Object to represent Google Sheet."""

    def __init__(
        self, spreadsheet_id: str, logger: logging.Logger | None = None
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)

        # Authorize class to use Sheets API
        self.service: Any = self.setup_service()

        # Unique ID for the spreadsheet
        self.spreadsheet_id = spreadsheet_id

        # Store the name of the first sheet in the workbook
        self.default_sheet_name = self.get_first_sheet_name()

    def setup_service(self) -> Any:
        """Sets up the service for the spreadsheet."""
        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        directory = "."
        secret_file = path.join(directory, "client_secret.json")

        credentials = service_account.Credentials.from_service_account_file(
            secret_file, scopes=scopes
        )

        return build("sheets", "v4", credentials=credentials, cache_discovery=False)

    def add_last_updated_timestamp(
        self, sheet_name: str | None = None, cell: str = "A1"
    ) -> None:
        """Add a 'Last Updated' timestamp label and value to the sheet."""

        # Get the current timestamp
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not sheet_name:
            sheet_name = self.default_sheet_name

        # Prepare the values for the timestamp
        values = [["Last Updated", timestamp]]

        # Specify the full range for the timestamp
        # full_range = f"{sheet_name}!{cell}"

        # Write the timestamp to the specified cell in the Google Sheet
        self.write_values_to_sheet_range(values, cell, sheet_name=sheet_name)

    def get_first_sheet_name(self) -> str:
        """Fetch the name of the first sheet in the spreadsheet."""
        sheet_metadata = (
            self.service.spreadsheets().get(spreadsheetId=self.spreadsheet_id).execute()
        )
        first_sheet_name = sheet_metadata.get("sheets", [])[0]["properties"]["title"]
        return first_sheet_name

    def write_values_to_sheet_range(
        self,
        values: list[list[Any]],
        cell_range: str,
        sheet_name: str | None = None,
    ) -> None:
        """Write a set of values to a specific sheet and range in a spreadsheet."""
        # Use provided sheet_name or default to the first sheet
        full_range = f"{sheet_name or self.default_sheet_name}!{cell_range}"
        body = {"values": values}
        value_input_option = "USER_ENTERED"
        result = (
            self.service.spreadsheets()
            .values()
            .update(
                spreadsheetId=self.spreadsheet_id,
                range=full_range,
                valueInputOption=value_input_option,
                body=body,
            )
            .execute()
        )
        self.logger.debug(
            "%s cells updated for %s (%d row(s))",
            full_range,
            result.get("updatedRange"),
            result.get("updatedCells"),
        )

    def clear_sheet_range(
        self, cell_range: str, sheet_name: str | None = None
    ) -> None:
        """Clears (values only) a given cell range in a specific sheet."""
        # Use provided sheet_name or default to the first sheet
        full_range = f"{sheet_name or self.default_sheet_name}!{cell_range}"
        result = (
            self.service.spreadsheets()
            .values()
            .clear(
                spreadsheetId=self.spreadsheet_id,
                range=full_range,
                body={},  # Must be empty
            )
            .execute()
        )
        self.logger.debug("Range %s cleared.", result.get("clearedRange"))

    def get_values_from_range(
        self, cell_range: str, sheet_name: str | None = None
    ) -> list[list[Any]]:
        """Fetch values from a specific sheet and range."""
        # Use provided sheet_name or default to the first sheet
        full_range = f"{sheet_name or self.default_sheet_name}!{cell_range}"
        result = (
            self.service.spreadsheets()
            .values()
            .get(spreadsheetId=self.spreadsheet_id, range=full_range)
            .execute()
        )
        return result.get("values", [])
