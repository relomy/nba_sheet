import json
import re
from typing import List, Optional
import logging

from services.html_parser import parse_html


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

        all_scripts = soup.find_all("script")
        ecr_data = None
        pattern = re.compile("var ecrData = (.*?);")

        for i, script in enumerate(all_scripts):

            if script is None or script.string is None:
                continue

            script_data = script.string

            if "ecrData" in script_data:
                mzz = pattern.search(script_data)
                if mzz:
                    ecr_data = json.loads(mzz.groups()[0])
                    break

        # stocks = json.loads(m.groups()[0])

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
            rows = table.find_all("tr")
            for row in rows:
                cols = row.find_all("td")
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

                if new_cols:
                    data.append(new_cols)
        else:
            if self.logger:
                self.logger.warning(
                    "Table with id 'rank-data' not found in the HTML content."
                )

        return data
