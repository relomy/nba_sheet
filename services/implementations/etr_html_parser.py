import logging
from datetime import datetime
from typing import Dict, List, Optional

from services.html_parser import parse_html


class EtrParser:
    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger

    def parse_etr_data(self, html_content: str) -> List[List[str]]:
        """Parse ECR table from the HTML content.

        Args:
            html_content (str): The raw HTML content as a string.
            position (str): The position to handle special cases like 'QB'.

        Returns:
            List[List[str]]: A list of rows, where each row is a list of string values.
        """
        # Use the generic html_parser to parse the content
        soup = parse_html(html_content)

        table = soup.find("table", id="table_1")
        data = []

        if table:
            # Extract header
            table_header = table.find("thead")
            header_rows = table_header.find_all("tr")
            header_row = header_rows[0]
            header_row2 = header_rows[1]
            header_cols = header_row.find_all("th")
            header_cols2 = header_row2.find_all("th")
            header = [ele.text.strip() for ele in header_cols2]
            data.append(header)

        # Extract table rows
        rows = table.find_all("tr")
        for row in rows:
            cols = row.find_all("td")
            new_cols = []

            for i, ele in enumerate(cols):
                txt = ele.text.strip()

                new_cols.append(txt)

            if new_cols:
                data.append(new_cols)
            else:
                if self.logger:
                    self.logger.warning("")

        return data

    def parse_injury_table(self, html_content: str) -> Dict[str, Dict[str, str]]:
        """Parse the NBA Injuries table and return player data in dictionary format.

        Args:
            html_content (str): The raw HTML content as a string.

        Returns:
            Dict[str, Dict[str, str]]: A dictionary with player names as keys and their stats as nested dictionaries.
        """
        soup = parse_html(html_content)
        table = soup.find("table", {"aria-label": "NBA Injuries"})

        if not table:
            if self.logger:
                self.logger.error("NBA Injuries table not found.")
            return {}

        # Extract header row
        header_row = table.find("thead").find("tr")
        headers = [th.text.strip() for th in header_row.find_all("th")]

        # Dictionary to store player data
        players_dict = {}

        # Extract table rows
        rows = table.find("tbody").find_all("tr")
        for row in rows:
            cols = row.find_all("td")
            player_data = [col.text.strip() for col in cols]

            # Use player name as the dictionary key
            player_name = player_data[0]
            players_dict[player_name] = dict(zip(headers[1:], player_data[1:]))

        return players_dict

    def parse_projections_last_updated(self, html_content: str) -> Optional[datetime]:
        """Extract the 'Projections Last Updated' timestamp from ETR HTML."""
        try:
            soup = parse_html(html_content)
            table = soup.find("table", {"data-footable_id": "347929"})
            if not table:
                self.logger.error("Projections Last Updated table not found.")
                return None

            # Locate the timestamp row
            for row in table.find_all("tr"):
                cols = row.find_all("td")
                if cols and "Projections Last Updated" in cols[0].text:
                    timestamp_str = cols[1].text.strip()
                    return datetime.strptime(timestamp_str, "%m/%d/%Y, %H:%M:%S")

            self.logger.error("Projections Last Updated timestamp not found.")
        except Exception as ex:
            self.logger.error(f"Error parsing 'Projections Last Updated': {ex}")
        return None

    # Combine header and row data into a dictionary
    @staticmethod
    def list_to_dict(data):
        # Separate header and rows
        header = data[0]
        rows = data[1:]

        # Assign names to empty header fields
        cleaned_header = []
        unnamed_count = 1
        for h in header:
            if h == "":
                cleaned_header.append(f"Unnamed{unnamed_count}")
                unnamed_count += 1
            else:
                cleaned_header.append(h)

        # Dictionary to store all player data
        players_dict = {}

        # Process each row
        for row in rows:
            # Use player name as the dictionary key
            player_name = row[0]

            # Create dictionary for the player's data
            players_dict[player_name] = dict(zip(cleaned_header[1:], row[1:]))

        return players_dict
