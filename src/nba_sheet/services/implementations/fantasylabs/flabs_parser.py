import csv
import io
import logging

from nba_sheet.services.types import ProjectionTable


class FlabsParser:
    """
    Converts FantasyLabs CSV rows into an ETR-shaped projection dictionary.
    """

    def __init__(self, logger: logging.Logger | None = None):
        self.logger = logger or logging.getLogger(__name__)

    def parse(self, csv_rows: list[dict[str, str]]) -> ProjectionTable:
        """
        Input:  List of CSV row dictionaries from FlabsCSVDownloader
        Output: Dict keyed by player name with ETR-shaped projection values
        """
        results: ProjectionTable = {}

        for row in csv_rows:
            try:
                name = row.get("PlayerName", "").strip()
                if not name:
                    continue

                team = row.get("Team", "").strip()
                opp = row.get("Opp", "").strip()
                position = row.get("Position", "").strip()

                # Build GAME string ("TEAM@OPP")
                game = f"{team}@{opp}" if team and opp else ""

                # Convert numeric values safely
                def to_float(v):
                    try:
                        return float(v)
                    except (TypeError, ValueError):
                        return 0.0

                minutes = to_float(row.get("Minutes", 0))
                dk_points = to_float(row.get("FantasyPointsDraftKings", 0.0))

                # Build final player structure
                results[name] = {
                    "Team": team,
                    "DK Position": position,
                    "DK Salary": None,  # added later from DK sheet
                    "Minutes": minutes,
                    "DK Points": dk_points,
                    "DK Ceiling": None,  # FLabs CSV does not provide ceiling
                    "DK Own": None,  # FLabs CSV does not provide ownership
                    "Game": game,
                    "Tipoff (ET)": None,  # filled by schedule service
                }

            except (AttributeError, TypeError, ValueError) as ex:
                self.logger.error(f"Error parsing row for player: {row} -> {ex}")

        self.logger.info(f"FLabsParser: Parsed {len(results)} players.")
        return results

    @staticmethod
    def read_csv_bytes(csv_bytes: bytes) -> list[dict[str, str]]:
        """
        Convert raw CSV bytes into a list of dicts (one per row).
        Each row is keyed by its column header.
        """
        if not csv_bytes:
            return []

        # Decode to text
        text = csv_bytes.decode("utf-8", errors="replace")

        # Use io.StringIO so csv.DictReader can parse it
        f = io.StringIO(text)

        reader = csv.DictReader(f)
        return [row for row in reader]
