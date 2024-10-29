import logging

from services.google_sheets_service import Sheet


class DfsDkSheet(Sheet):
    def __init__(self, logger: logging.Logger = None) -> None:
        self.spreadsheet_id = "18F1MiKpVvUXiywjn8NL2dpPkBxDVGLW3CFL0QdLq-0w"
        super().__init__(self.spreadsheet_id, logger)
