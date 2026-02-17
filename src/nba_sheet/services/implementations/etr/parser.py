from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional

from nba_sheet.services.html_parser import parse_html
from nba_sheet.services.implementations.etr.assemble import list_to_dict
from nba_sheet.services.implementations.etr.extract_html import extract_html_rows
from nba_sheet.services.implementations.etr.extract_json import (
    ProjectionsNotAvailable,
    extract_json_rows,
)
from nba_sheet.services.implementations.etr.filters import filter_and_collapse
from nba_sheet.services.implementations.etr.normalizers import dbg, err


class EtrParser:
    """Public façade that orchestrates extraction (JSON-first), filtering, and utilities."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        if not self.logger.handlers:
            self.logger.addHandler(logging.NullHandler())

    def parse_etr_data(
        self, html_content: str, filter_slates: bool = True
    ) -> List[List[str]]:
        """
        JSON-first parser: try embedded PROJECTION_DATASET JSON, then generic JSON,
        then fall back to legacy HTML table. Returns [header, *rows].
        """
        soup = parse_html(html_content)

        # JSON first
        try:
            rows = extract_json_rows(soup, logger=self.logger)
            if rows:
                pre = max(0, len(rows) - 1)
                dbg(self.logger, "Parsed embedded JSON (pre-filter rows: %d).", pre)
                header, body = rows[0], rows[1:]
                rows = filter_and_collapse(
                    header, body, filter_slates=filter_slates
                )  # [header, *filtered]
                post = max(0, len(rows) - 1)
                dbg(self.logger, "After DK/MAIN/default filter: %d rows.", post)
                return rows
        except ProjectionsNotAvailable as ex:
            self.logger.info(f"ETR message-only payload: {ex}")
            return []  # graceful early return
        except Exception as ex:
            err(self.logger, f"JSON parse failure: {ex}")

        # HTML fallback (if JSON absent)
        container = soup.find("div", {"class": "nba-dfs-projections"}) or soup
        rows = extract_html_rows(container)
        if rows:
            dbg(self.logger, "Parsed projections from HTML table path.")
            return rows

        err(self.logger, "Failed to parse projections: no table or JSON found.")
        return []

    def parse_injury_table(self, html_content: str) -> Dict[str, Dict[str, str]]:
        """Parse the NBA Injuries table and return {player_name: {col: val}}."""
        soup = parse_html(html_content)
        table = soup.find("table", {"aria-label": "NBA Injuries"})
        if not table:
            err(self.logger, "NBA Injuries table not found.")
            return {}

        header_row = table.find("thead").find("tr")
        headers = [th.text.strip() for th in header_row.find_all("th")]

        players_dict: Dict[str, Dict[str, str]] = {}
        for row in table.find("tbody").find_all("tr"):
            cols = row.find_all("td")
            player_data = [col.text.strip() for col in cols]
            if not player_data:
                continue
            player_name = player_data[0]
            players_dict[player_name] = dict(zip(headers[1:], player_data[1:]))

        return players_dict

    def parse_projections_last_updated(self, html_content: str) -> Optional[datetime]:
        """Extract the 'Projections Last Updated' timestamp from ETR HTML."""
        try:
            soup = parse_html(html_content)
            div = soup.find("div", {"class": "nba-dfs-projections"})
            if not div:
                err(self.logger, "Projections container not found.")
                return None

            ts = (div.attrs or {}).get("data-updated-at", "")
            if not ts:
                err(self.logger, "Projections Last Updated timestamp not found.")
                return None

            dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S%z")
            return dt.astimezone(timezone.utc)
        except Exception as ex:
            err(self.logger, "Error parsing 'Projections Last Updated': %s", ex)
            return None

    # expose the utility for callers that need dict form
    @staticmethod
    def list_to_dict(data: List[List[str]]) -> Dict[str, Dict[str, str]]:
        return list_to_dict(data)
