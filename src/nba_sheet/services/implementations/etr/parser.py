from __future__ import annotations

import logging
from datetime import UTC, datetime

from nba_sheet.services.html_parser import parse_html
from nba_sheet.services.implementations.etr.assemble import list_to_dict
from nba_sheet.services.implementations.etr.extract_html import extract_html_rows
from nba_sheet.services.implementations.etr.extract_json import (
    ProjectionsNotAvailable,
    extract_json_rows,
)
from nba_sheet.services.implementations.etr.filters import filter_and_collapse
from nba_sheet.services.implementations.etr.normalizers import dbg, err


def _injury_record(headers: list[str], player_data: list[str]) -> dict[str, str]:
    if len(player_data) != len(headers):
        raise ValueError(
            f"NBA Injuries table row for {player_data[0]!r} has {len(player_data)} cells "
            f"but the header has {len(headers)} columns."
        )
    return dict(zip(headers[1:], player_data[1:], strict=True))


class EtrParser:
    """Public façade that orchestrates extraction (JSON-first), filtering, and utilities."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self.logger = logger or logging.getLogger(__name__)
        if not self.logger.handlers:
            self.logger.addHandler(logging.NullHandler())

    def parse_etr_data(self, html_content: str, filter_slates: bool = True) -> list[list[str]]:
        """
        JSON-first parser: try embedded PROJECTION_DATASET JSON, then generic JSON,
        then fall back to legacy HTML table. Returns [header, *rows].
        """
        rows, from_json = self._extract_rows(html_content)
        return self._filter_rows(rows, filter_slates) if from_json else rows

    def parse_etr_tables(self, html_content: str) -> tuple[list[list[str]], list[list[str]]]:
        """Return MAIN and all-slate tables from the same extraction."""
        rows, from_json = self._extract_rows(html_content)
        if from_json:
            return self._filter_rows(rows, True), self._filter_rows(rows, False)
        return rows, rows

    def is_not_published(self, html_content: str) -> bool:
        """Is this the message-only "projections not yet available" payload?"""
        try:
            extract_json_rows(parse_html(html_content))
        except ProjectionsNotAvailable:
            return True
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            return False
        return False

    def _filter_rows(self, rows: list[list[str]], filter_slates: bool) -> list[list[str]]:
        dbg(self.logger, "Parsed embedded JSON (pre-filter rows: %d).", len(rows) - 1)
        filtered = filter_and_collapse(rows[0], rows[1:], filter_slates=filter_slates)
        dbg(self.logger, "After DK/MAIN/default filter: %d rows.", len(filtered) - 1)
        return filtered

    def _extract_rows(self, html_content: str) -> tuple[list[list[str]], bool]:
        soup = parse_html(html_content)

        # JSON first
        try:
            rows = extract_json_rows(soup, logger=self.logger)
            if rows:
                return rows, True
        except ProjectionsNotAvailable as ex:
            self.logger.info(f"ETR message-only payload: {ex}")
            return [], False
        except (ValueError, TypeError, KeyError, IndexError, AttributeError) as ex:
            err(self.logger, f"JSON parse failure: {ex}")

        # HTML fallback (if JSON absent)
        container = soup.find("div", {"class": "nba-dfs-projections"}) or soup
        rows = extract_html_rows(container)
        if rows:
            dbg(self.logger, "Parsed projections from HTML table path.")
            return rows, False

        err(self.logger, "Failed to parse projections: no table or JSON found.")
        return [], False

    def parse_injury_table(self, html_content: str) -> dict[str, dict[str, str]]:
        """Parse the NBA Injuries table and return {player_name: {col: val}}."""
        soup = parse_html(html_content)
        table = soup.find("table", {"aria-label": "NBA Injuries"})
        if not table:
            err(self.logger, "NBA Injuries table not found.")
            return {}

        header_row = table.find("thead").find("tr")
        headers = [th.text.strip() for th in header_row.find_all("th")]

        players_dict: dict[str, dict[str, str]] = {}
        for row in table.find("tbody").find_all("tr"):
            cols = row.find_all("td")
            player_data = [col.text.strip() for col in cols]
            if not player_data:
                continue
            player_name = player_data[0]
            players_dict[player_name] = _injury_record(headers, player_data)

        return players_dict

    def parse_projections_last_updated(self, html_content: str) -> datetime | None:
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
            return dt.astimezone(UTC)
        except (ValueError, TypeError, AttributeError) as ex:
            err(self.logger, "Error parsing 'Projections Last Updated': %s", ex)
            return None

    # expose the utility for callers that need dict form
    @staticmethod
    def list_to_dict(data: list[list[str]]) -> dict[str, dict[str, str]]:
        return list_to_dict(data)
