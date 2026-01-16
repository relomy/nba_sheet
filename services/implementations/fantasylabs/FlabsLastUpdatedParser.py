import re
from datetime import datetime

from bs4 import BeautifulSoup


class FlabsLastUpdatedParser:
    """
    Scrapes the FantasyLabs NBA Player Models page for the 'Last Updated' timestamp.
    Example HTML:
        <em>Last Updated: 12-06-2025 09:53:02 AM</em>
    """

    URL = "https://www.fantasylabs.com/nba/player-models/"

    # matches: Last Updated: 12-06-2025 09:53:02 AM
    LAST_UPDATED_REGEX = re.compile(
        r"Last Updated[:\s]*([0-9]{2}-[0-9]{2}-[0-9]{4}\s+[0-9]{1,2}:[0-9]{2}:[0-9]{2}\s+[AP]M)",
        re.IGNORECASE,
    )

    def __init__(self, session, logger=None):
        self.session = session
        self.logger = logger

    def fetch_last_updated(self):
        """Returns a datetime or None."""
        resp = self.session.get(self.URL, timeout=10)
        if not resp.ok:
            raise RuntimeError(f"Failed to load FLabs page: {resp.status_code}")

        with open("flabs_last_updated_page.html", "w", encoding="utf-8") as f:
            f.write(resp.text)

        exit(0)
        soup = BeautifulSoup(resp.text, "html.parser")

        # Search all <em> tags for "Last Updated"
        for em in soup.find_all("em"):
            text = em.get_text(" ", strip=True)
            match = self.LAST_UPDATED_REGEX.search(text)
            if match:
                ts_str = match.group(1)
                try:
                    dt = datetime.strptime(ts_str, "%m-%d-%Y %I:%M:%S %p")
                    if self.logger:
                        self.logger.info(f"FantasyLabs Last Updated: {dt}")
                    return dt
                except Exception as e:
                    if self.logger:
                        self.logger.warning(f"Timestamp parse failed: {e}")

        if self.logger:
            self.logger.warning("Could not find FLabs Last Updated timestamp")

        return None
