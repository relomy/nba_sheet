from __future__ import annotations

from typing import Any

from services.dfs_sheet_service import DfsSheetService
from services.sheet_config import SheetNames, SheetRanges

LineupResult = dict[str, Any]
OptimalLineups = dict[str, LineupResult]


def write_final_outputs(
    sheet: DfsSheetService,
    optimal_lineups: OptimalLineups,
    ignored_players: list[str],
    required_players: list[str],
) -> None:
    """Write final lineups and update sheet."""
    if optimal_lineups:
        sheet.write_lineups(
            optimal_lineups,
            sheet_name=SheetNames.ADAM_OPTO,
            starting_cell=SheetRanges.ADAM_OPTO_LINEUPS_START,
        )
        sheet.write_ignored_players(ignored_players)
        sheet.write_required_players(required_players)
        sheet.add_last_updated_timestamp(
            sheet_name=SheetNames.ADAM_OPTO, cell=SheetRanges.LAST_UPDATED_CELL
        )
