from __future__ import annotations

from typing import Any, cast

from pytest import raises

from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.final_outputs import write_final_outputs
from nba_sheet.services.sheet_config import SheetNames, SheetRanges
from nba_sheet.services.types import EtrTopNAnalysis, OptimalLineups


class FakeSheet:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def clear_sheet_range(self, *args, **kwargs) -> None:
        self.calls.append(("clear_sheet_range", args, kwargs))

    def write_lineups(self, *args, **kwargs) -> None:
        self.calls.append(("write_lineups", args, kwargs))

    def write_ignored_players(self, *args, **kwargs) -> None:
        self.calls.append(("write_ignored_players", args, kwargs))

    def write_required_players(self, *args, **kwargs) -> None:
        self.calls.append(("write_required_players", args, kwargs))

    def add_last_updated_timestamp(self, *args, **kwargs) -> None:
        self.calls.append(("add_last_updated_timestamp", args, kwargs))


def test_write_final_outputs_rejects_positional_tail_args() -> None:
    sheet = FakeSheet()

    with raises(TypeError):
        cast(Any, write_final_outputs)(
            cast(DfsSheetService, sheet),
            {},
            None,
            ["Ignore Me"],
            ["Lock Me"],
        )


def test_write_final_outputs_clears_before_writing_and_passes_analysis() -> None:
    sheet = FakeSheet()
    optimal_lineups: OptimalLineups = {
        "ETR DK Points": {
            "Lineup": [],
            "Total Salary": 0,
            "Total ETR DK Points": 0,
        }
    }
    etr_topn_analysis: EtrTopNAnalysis = {
        "requested_count": 5,
        "found_count": 4,
        "min_lineup_diff": 2,
        "must_have_min_appearances": 3,
        "core_locks": ["PG1"],
        "must_haves": ["SG1"],
        "strong_pool": ["SF1"],
        "exposures": [],
        "ranked_lineups": [],
        "warning": "Requested 5 ETR Top-N lineups but found 4.",
    }

    write_final_outputs(
        cast(DfsSheetService, sheet),
        optimal_lineups,
        etr_topn_analysis=etr_topn_analysis,
        ignored_players=["Ignore Me"],
        required_players=["Lock Me"],
    )

    assert [name for name, _, _ in sheet.calls] == [
        "clear_sheet_range",
        "write_lineups",
        "write_ignored_players",
        "write_required_players",
        "add_last_updated_timestamp",
    ]
    assert sheet.calls[0] == (
        "clear_sheet_range",
        (),
        {"cell_range": SheetRanges.ADAM_OPTO_OUTPUT_CLEAR, "sheet_name": SheetNames.ADAM_OPTO},
    )
    assert sheet.calls[1] == (
        "write_lineups",
        (optimal_lineups,),
        {
            "etr_topn_analysis": etr_topn_analysis,
            "sheet_name": SheetNames.ADAM_OPTO,
            "starting_cell": SheetRanges.ADAM_OPTO_LINEUPS_START,
        },
    )
