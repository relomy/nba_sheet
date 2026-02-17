import logging
from typing import Optional


class FlabsCSVDownloader:
    BASE_URL = "https://www.fantasylabs.com/nba/player-models/projections/download/"

    def __init__(self, session, logger: Optional[logging.Logger] = None):
        self.session = session
        self.logger = logger or logging.getLogger(__name__)

    def download(self, metadata, save_to: Optional[str] = None) -> bytes:
        """
        Downloads the CSV using metadata.csv_date_str.
        Returns raw CSV bytes. If save_to is provided, the CSV will also be written to that file path.
        """
        url = self.BASE_URL + metadata["csv_date_str"]

        self.logger.info(f"Downloading FLabs CSV: {url}")

        resp = self.session.get(url, timeout=20)
        if not resp.ok:
            raise RuntimeError(f"FLabs CSV download failed: {resp.status_code}")

        content = resp.content

        if save_to:
            try:
                with open(save_to, "wb") as f:
                    f.write(content)
                self.logger.info(f"Saved FLabs CSV to {save_to}")
            except Exception as ex:
                self.logger.error(f"Failed to save FLabs CSV to {save_to}: {ex}")

        return content
