from __future__ import annotations

import pytest
from dfs_common.sheets import SheetClient

from nba_sheet.services.dfs_sheet_repository import DfsSheetRepository
from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.sheet_config import SheetNames, SheetRanges
from nba_sheet.services.sheets_service import SHEETS_NUM_RETRIES, build_dfs_sheet_service, make_sheet_client


class FakeService:
    def __init__(self, values_by_range=None, sheets_metadata=None):
        self.values_by_range = values_by_range or {}
        self.sheets_metadata = sheets_metadata or [{"properties": {"title": "Sheet1"}}]
        self.updated = []
        self.cleared = []
        self.gets = []
        self._action = None
        self._range = None
        self._body = None

    def spreadsheets(self):
        return self

    def values(self):
        return self

    def get(self, spreadsheetId=None, range=None, fields=None):
        self._action = "get"
        self._range = range
        return self

    def update(self, spreadsheetId=None, range=None, valueInputOption=None, body=None):
        self._action = "update"
        self._range = range
        self._body = body
        return self

    def clear(self, spreadsheetId=None, range=None, body=None):
        self._action = "clear"
        self._range = range
        return self

    def execute(self, num_retries=0):  # mirrors googleapiclient HttpRequest.execute
        if self._action == "get":
            if self._range is None:
                return {"sheets": self.sheets_metadata}
            self.gets.append(self._range)
            return {"values": self.values_by_range.get(self._range, [])}
        if self._action == "update":
            self.updated.append((self._range, self._body))
            updated_cells = sum(len(row) for row in (self._body or {}).get("values", []))
            return {"updatedCells": updated_cells}
        if self._action == "clear":
            self.cleared.append(self._range)
            return {"clearedRange": self._range}
        raise AssertionError("Unexpected action")


def _make_service(values_by_range=None):
    service = FakeService(values_by_range=values_by_range)
    client = SheetClient(spreadsheet_id="sheet-id", service=service)
    repo = DfsSheetRepository(client)
    return DfsSheetService(repo), service


def test_get_ignored_and_required_players_reads_expected_ranges():
    values_by_range = {
        "AdamOpto!I4:I12": [["X"], ["Y"]],
        "AdamOpto!J4:J12": [["A"]],
    }
    sheet, service = _make_service(values_by_range=values_by_range)

    assert sheet.get_ignored_players() == ["X", "Y"]
    assert sheet.get_required_players() == ["A"]
    assert service.gets == ["AdamOpto!I4:I12", "AdamOpto!J4:J12"]


def test_write_ignored_and_required_players_clears_and_writes():
    sheet, service = _make_service()

    sheet.write_ignored_players(["P1", "P2"])
    sheet.write_required_players(["P3"])

    assert service.cleared == [
        "AdamOpto!I15:I24",
        "AdamOpto!J15:J24",
    ]
    assert service.updated[0][0] == "AdamOpto!I14"
    assert service.updated[1][0] == "AdamOpto!J14"


def test_clear_players_calculates_range():
    sheet, service = _make_service()

    sheet.clear_players(3, SheetNames.ADAM_OPTO, SheetRanges.IGNORED_CLEAR_START)

    assert service.cleared == ["AdamOpto!I15:I17"]


def test_write_lineups_passes_analysis_to_domain_builder(monkeypatch: pytest.MonkeyPatch):
    sheet, service = _make_service()
    captured = {}

    def fake_build_lineup_values(optimal_lineups, etr_topn_analysis=None):
        captured["optimal_lineups"] = optimal_lineups
        captured["etr_topn_analysis"] = etr_topn_analysis
        return [["Rendered"]]

    monkeypatch.setattr("nba_sheet.services.dfs_sheet_service.build_lineup_values", fake_build_lineup_values)

    optimal_lineups = {
        "ETR DK Points": {
            "Lineup": [],
            "Total Salary": 0,
            "Total ETR DK Points": 0,
        }
    }
    etr_topn_analysis = {
        "requested_count": 5,
        "found_count": 5,
        "min_lineup_diff": 2,
        "must_have_min_appearances": 3,
        "core_locks": ["PG1"],
        "must_haves": [],
        "strong_pool": ["SG1"],
        "exposures": [],
        "ranked_lineups": [],
        "warning": None,
    }

    sheet.write_lineups(optimal_lineups, etr_topn_analysis=etr_topn_analysis)

    assert captured == {
        "optimal_lineups": optimal_lineups,
        "etr_topn_analysis": etr_topn_analysis,
    }
    assert service.updated[0] == ("AdamOpto!A1", {"values": [["Rendered"]]})


def test_write_lineups_uses_default_range():
    sheet, service = _make_service()

    optimal_lineups = {
        "FPTS": {
            "Lineup": [
                {
                    "Name": "A",
                    "Position": "PG",
                    "Team": "T1",
                    "Salary": 3000,
                    "FPTS": 20,
                }
            ],
            "Total Salary": 3000,
            "Total FPTS": 20,
        }
    }

    sheet.write_lineups(optimal_lineups)

    assert service.updated[0][0] == "AdamOpto!A1"


def test_add_last_updated_timestamp_writes_cell():
    sheet, service = _make_service()

    sheet.add_last_updated_timestamp(sheet_name=SheetNames.ADAM_OPTO, cell=SheetRanges.LAST_UPDATED_CELL)

    assert service.updated[0][0] == "AdamOpto!A1"


def test_build_dfs_sheet_service_uses_injected_service():
    service = FakeService()
    sheet = build_dfs_sheet_service(service=service, spreadsheet_id="sheet-id")

    sheet.write_values_to_sheet_range([["X"]], "A1", sheet_name="Sheet1")

    assert service.updated[0][0] == "Sheet1!A1"


def test_make_sheet_client_retries_transient_sheets_errors():
    client = make_sheet_client(spreadsheet_id="sheet-id", service=FakeService())

    assert client.num_retries == SHEETS_NUM_RETRIES == 5


@pytest.mark.parametrize("spreadsheet_id", [None, ""])
def test_build_dfs_sheet_service_requires_spreadsheet_id(spreadsheet_id):
    with pytest.raises(ValueError, match="SPREADSHEET_ID"):
        build_dfs_sheet_service(service=FakeService(), spreadsheet_id=spreadsheet_id)
