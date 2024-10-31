from os import path
import logging
import logging.config

from google.oauth2 import service_account
from googleapiclient.discovery import build

logging.config.fileConfig("logging.ini")


class Sheet:
    """Object to represent Google Sheet."""

    def __init__(self, spreadsheet_id: str, logger: logging.Logger = None) -> None:
        self.logger = logger or logging.getLogger(__name__)

        # authorize class to use sheets API
        self.service = self.setup_service()

        # unique ID for NFL DK spreadsheet
        self.spreadsheet_id = spreadsheet_id

    def setup_service(self) -> None:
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

    def find_sheet_id(self, title: str) -> str:
        """Find the spreadsheet ID based on title."""
        sheet_metadata = (
            self.service.spreadsheets().get(spreadsheetId=self.spreadsheet_id).execute()
        )
        sheets = sheet_metadata.get("sheets", "")
        for sheet in sheets:
            if title in sheet["properties"]["title"]:
                # logger.debug("Sheet ID for %s is %s", title, sheet["properties"]["sheetId"])
                return sheet["properties"]["sheetId"]

        return None

    def write_values_to_sheet_range(self, values, cell_range):
        """Write a set of values to a column in a spreadsheet."""
        body = {"values": values}
        value_input_option = "USER_ENTERED"
        result = (
            self.service.spreadsheets()
            .values()
            .update(
                spreadsheetId=self.spreadsheet_id,
                range=cell_range,
                valueInputOption=value_input_option,
                body=body,
            )
            .execute()
        )
        self.logger.info(
            "%s cells updated for %s (%d row(s))",
            cell_range,
            result.get("updatedRange"),
            result.get("updatedCells"),
        )

    def clear_sheet_range(self, cell_range):
        """Clears (values only) a given cell_range."""
        result = (
            self.service.spreadsheets()
            .values()
            .clear(
                spreadsheetId=self.spreadsheet_id,
                range=cell_range,
                body={},  # must be empty
            )
            .execute()
        )
        self.logger.info("Range %s cleared.", result.get("clearedRange"))

    # def get_values_from_self_range(self):
    #     result = (
    #         self.service.spreadsheets()
    #         .values()
    #         .get(spreadsheetId=self.spreadsheet_id, range=self.cell_range)
    #         .execute()
    #     )
    #     return result.get("values", [])

    def get_values_from_range(self, cell_range):
        result = (
            self.service.spreadsheets()
            .values()
            .get(spreadsheetId=self.spreadsheet_id, range=cell_range)
            .execute()
        )
        return result.get("values", [])

    # def sheet_letter_to_index(self, letter):
    #     """1-indexed"""
    #     return ord(letter.lower()) - 96

    # def header_index_to_letter(self, header):
    #     """1-indexed"""
    #     return chr(self.columns.index(header) + 97).upper()
