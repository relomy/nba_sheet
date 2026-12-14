"""Service layer for NBA sheet operations."""

import logging
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from nba_sheet.services.dfs_sheet_domain import build_lineup_values, build_player_list_values
from nba_sheet.services.dfs_sheet_repository import DfsSheetRepository
from nba_sheet.services.sheet_config import SheetNames, SheetRanges

if TYPE_CHECKING:
    from nba_sheet.services.types import EtrTopNAnalysis, OptimalLineups


class DfsSheetService:
    def __init__(self, repo: DfsSheetRepository, now: Callable[[], datetime]) -> None:
        self._repo = repo
        # A callable, not a value: each "Last Updated" cell is stamped when its sheet is written, later in the run.
        self._now = now
        self._logger = logging.getLogger(__name__)

    def add_last_updated_timestamp(self, sheet_name: str | None = None, cell: str = "A1") -> None:
        timestamp = self._now().strftime("%Y-%m-%d %H:%M:%S")
        values = [["Last Updated", timestamp]]
        self.write_values_to_sheet_range(values, cell, sheet_name=sheet_name)

    def write_values_to_sheet_range(
        self,
        values: list[list[Any]],
        cell_range: str,
        sheet_name: str | None = None,
    ) -> None:
        self._repo.write_range(values, cell_range, sheet_name=sheet_name)

    def clear_sheet_range(self, cell_range: str, sheet_name: str | None = None) -> None:
        self._repo.clear_range(cell_range, sheet_name=sheet_name)

    def get_values_from_range(self, cell_range: str, sheet_name: str | None = None) -> list[list[Any]]:
        return self._repo.read_range(cell_range, sheet_name=sheet_name)

    def get_ignored_players(
        self,
        sheet_name: str = SheetNames.ADAM_OPTO,
        cell_range: str = SheetRanges.IGNORED_READ_RANGE,
    ) -> list[str]:
        ignored_values = self.get_values_from_range(sheet_name=sheet_name, cell_range=cell_range)
        return [row[0] for row in ignored_values if row]

    def get_required_players(
        self,
        sheet_name: str = SheetNames.ADAM_OPTO,
        cell_range: str = SheetRanges.REQUIRED_READ_RANGE,
    ) -> list[str]:
        required_values = self.get_values_from_range(sheet_name=sheet_name, cell_range=cell_range)
        return [row[0] for row in required_values if row]

    def _write_player_list(
        self,
        players_info: list[str],
        sheet_name: str,
        starting_cell: str,
        clear_start_cell: str,
        num_rows: int,
    ) -> None:
        self.clear_players(num_rows, sheet_name, clear_start_cell)
        values = build_player_list_values(players_info)
        self.write_values_to_sheet_range(values, cell_range=starting_cell, sheet_name=sheet_name)

    def write_ignored_players(
        self,
        ignored_players_info: list[str],
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.IGNORED_WRITE_START,
    ) -> None:
        self._write_player_list(
            ignored_players_info,
            sheet_name,
            starting_cell,
            SheetRanges.IGNORED_CLEAR_START,
            SheetRanges.PLAYER_LIST_ROWS,
        )

    def write_required_players(
        self,
        required_players_info: list[str],
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.REQUIRED_WRITE_START,
    ) -> None:
        self._write_player_list(
            required_players_info,
            sheet_name,
            starting_cell,
            SheetRanges.REQUIRED_CLEAR_START,
            SheetRanges.PLAYER_LIST_ROWS,
        )

    def clear_players(self, num_rows: int, sheet_name: str, starting_cell: str) -> None:
        column_letter = "".join([char for char in starting_cell if char.isalpha()])
        start_row = int("".join([char for char in starting_cell if char.isdigit()]))
        end_row = start_row + num_rows - 1
        cell_range = f"{column_letter}{start_row}:{column_letter}{end_row}"
        self.clear_sheet_range(cell_range=cell_range, sheet_name=sheet_name)

    def clear_ignored_players(
        self,
        num_rows: int = SheetRanges.PLAYER_LIST_ROWS,
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.IGNORED_CLEAR_START,
    ):
        self.clear_players(num_rows, sheet_name, starting_cell)

    def clear_required_players(
        self,
        num_rows: int = SheetRanges.PLAYER_LIST_ROWS,
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.REQUIRED_CLEAR_START,
    ):
        self.clear_players(num_rows, sheet_name, starting_cell)

    def write_lineups(
        self,
        optimal_lineups: "OptimalLineups",
        etr_topn_analysis: "EtrTopNAnalysis | None" = None,
        sheet_name: str = SheetNames.ADAM_OPTO,
        starting_cell: str = SheetRanges.ADAM_OPTO_LINEUPS_DEFAULT,
    ) -> None:
        values = build_lineup_values(optimal_lineups, etr_topn_analysis=etr_topn_analysis)
        self.write_values_to_sheet_range(values, starting_cell, sheet_name=sheet_name)
