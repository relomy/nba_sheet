import logging
from datetime import datetime
from typing import Any

from dfs_common.sheets import SheetClient, service_account_provider


class Sheet:
    """Object to represent Google Sheet."""

    def __init__(
        self, spreadsheet_id: str, logger: logging.Logger | None = None
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.spreadsheet_id = spreadsheet_id
        self._client = SheetClient(
            spreadsheet_id=spreadsheet_id,
            credentials_provider=service_account_provider("client_secret.json"),
            logger=self.logger,
        )
        self.default_sheet_name = self.get_first_sheet_name()

    def setup_service(self) -> Any:
        """Return the configured Sheets API service."""
        return self._client.service

    def add_last_updated_timestamp(
        self, sheet_name: str | None = None, cell: str = "A1"
    ) -> None:
        """Add a 'Last Updated' timestamp label and value to the sheet."""

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if not sheet_name:
            sheet_name = self.default_sheet_name

        values = [["Last Updated", timestamp]]
        self.write_values_to_sheet_range(values, cell, sheet_name=sheet_name)

    def get_first_sheet_name(self) -> str:
        """Fetch the name of the first sheet in the spreadsheet."""
        sheet_metadata = (
            self._client.service.spreadsheets()
            .get(spreadsheetId=self.spreadsheet_id)
            .execute()
        )
        return sheet_metadata.get("sheets", [])[0]["properties"]["title"]

    def write_values_to_sheet_range(
        self,
        values: list[list[Any]],
        cell_range: str,
        sheet_name: str | None = None,
    ) -> None:
        """Write a set of values to a specific sheet and range in a spreadsheet."""
        full_range = f"{sheet_name or self.default_sheet_name}!{cell_range}"
        self._client.write_values(values, full_range, value_input_option="USER_ENTERED")

    def clear_sheet_range(
        self, cell_range: str, sheet_name: str | None = None
    ) -> None:
        """Clears (values only) a given cell range in a specific sheet."""
        full_range = f"{sheet_name or self.default_sheet_name}!{cell_range}"
        self._client.clear_range(full_range)

    def get_values_from_range(
        self, cell_range: str, sheet_name: str | None = None
    ) -> list[list[Any]]:
        """Fetch values from a specific sheet and range."""
        full_range = f"{sheet_name or self.default_sheet_name}!{cell_range}"
        return self._client.get_values(full_range)
