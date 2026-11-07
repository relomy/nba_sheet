import json
import logging
import re
from typing import List, Optional

from nba_sheet.services.html_parser import parse_html


class EcrParser:
    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger

    def parse_ecr_data(self, html_content: str, position: str) -> List[List[str]]:
        """Parse ECR table from the HTML content.

        Args:
            html_content (str): The raw HTML content as a string.
            position (str): The position to handle special cases like 'QB'.

        Returns:
            List[List[str]]: A list of rows, where each row is a list of string values.
        """
        # Use the generic html_parser to parse the content
        soup = parse_html(html_content)

        _check_embedded_ecr_json(soup)

        table = soup.find("table", id="rank-data")
        data = []

        if table:
            # Extract header
            table_header = table.find("thead")
            header_row = table_header.find("tr")
            header_cols = header_row.find_all("th")
            header = [ele.text.strip() for ele in header_cols]
            data.append(header)

            # Extract table rows
            for row in table.find_all("tr"):
                new_cols = _parse_ecr_row(row.find_all("td"), position)
                if new_cols:
                    data.append(new_cols)
        else:
            if self.logger:
                self.logger.warning("Table with id 'rank-data' not found in the HTML content.")

        return data


def _check_embedded_ecr_json(soup) -> None:
    """Parse the first embedded ``var ecrData = ...`` JSON blob, if one exists."""
    pattern = re.compile("var ecrData = (.*?);")

    for script in soup.find_all("script"):
        if script is None or script.string is None:
            continue

        script_data = script.string

        if "ecrData" in script_data:
            mzz = pattern.search(script_data)
            if mzz:
                _ = json.loads(mzz.groups()[0])
                break


def _parse_ecr_row(cols, position: str) -> List[str]:
    new_cols = []

    for i, ele in enumerate(cols):
        if i == 2:  # Handling player name (column 3)
            txt: str = ele.find(class_="full-name").text
            txt = txt.replace(".", "")  # Remove periods (T.J. Yeldon, etc.)
        else:
            txt = ele.text.strip()

        # Replace JAC with JAX
        txt = txt.replace("JAC", "JAX")

        # Handle name correction for Mitchell Trubisky
        if position == "QB":
            txt = txt.replace("Mitch", "Mitchell")

        new_cols.append(txt)

    return new_cols
