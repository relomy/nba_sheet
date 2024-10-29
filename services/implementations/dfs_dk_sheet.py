import logging

from services.google_sheets_service import Sheet


class DfsDkSheet(Sheet):
    def __init__(self, logger: logging.Logger = None) -> None:
        self.spreadsheet_id = "REDACTED_SPREADSHEET_ID"
        super().__init__(self.spreadsheet_id, logger)
