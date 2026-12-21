from __future__ import annotations

import json
from typing import Any
from urllib.parse import unquote

import pytest
from dfs_common.sheets import SheetClient

from nba_sheet.services.dfs_sheet_repository import DfsSheetRepository
from nba_sheet.services.dfs_sheet_service import DfsSheetService
from nba_sheet.services.sheet_config import SheetNames, SheetRanges
from nba_sheet.services.sheets_service import SHEETS_NUM_RETRIES, build_dfs_sheet_service, make_sheet_client
from tests.clock_lock import FIXED_NOW

_SPREADSHEET_URL = "https://sheets.googleapis.com/v4/spreadsheets/sheet-id"


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.status_code = status_code
        self.content = json.dumps(payload).encode()

    def json(self):
        return json.loads(self.content)


class FakeSession:
    """Stands in for google-auth's AuthorizedSession: records requests, returns canned JSON."""

    def __init__(self, values_by_range=None, sheets_metadata=None):
        self.values_by_range = values_by_range or {}
        self.sheets_metadata = sheets_metadata or [{"properties": {"title": "Sheet1"}}]
        self.updated = []
        self.cleared = []
        self.gets = []

    def request(self, method, url, params=None, json: Any = None, timeout=None):
        if method == "GET" and url == _SPREADSHEET_URL:
            return FakeResponse({"sheets": self.sheets_metadata})
        prefix = f"{_SPREADSHEET_URL}/values/"
        if not url.startswith(prefix):
            raise AssertionError(f"Unexpected request: {method} {url}")
        target = url.removeprefix(prefix)
        if method == "GET":
            cell_range = unquote(target)
            self.gets.append(cell_range)
            return FakeResponse({"values": self.values_by_range.get(cell_range, [])})
        if method == "PUT":
            self.updated.append((unquote(target), json))
            return FakeResponse({"updatedCells": sum(len(row) for row in json["values"])})
        if method == "POST" and target.endswith(":clear"):
            cell_range = unquote(target.removesuffix(":clear"))
            self.cleared.append(cell_range)
            return FakeResponse({"clearedRange": cell_range})
        raise AssertionError(f"Unexpected request: {method} {url}")


def _make_service(values_by_range=None):
    session = FakeSession(values_by_range=values_by_range)
    client = SheetClient(spreadsheet_id="sheet-id", session=session)
    repo = DfsSheetRepository(client)
    return DfsSheetService(repo, now=lambda: FIXED_NOW), session


def test_get_ignored_and_required_players_reads_expected_ranges():
    values_by_range = {
        "AdamOpto!I4:I12": [["X"], ["Y"]],
        "AdamOpto!J4:J12": [["A"]],
    }
    sheet, session = _make_service(values_by_range=values_by_range)

    assert sheet.get_ignored_players() == ["X", "Y"]
    assert sheet.get_required_players() == ["A"]
    assert session.gets == ["AdamOpto!I4:I12", "AdamOpto!J4:J12"]


def test_write_ignored_and_required_players_clears_and_writes():
    sheet, session = _make_service()

    sheet.write_ignored_players(["P1", "P2"])
    sheet.write_required_players(["P3"])

    assert session.cleared == [
        "AdamOpto!I15:I24",
        "AdamOpto!J15:J24",
    ]
    assert session.updated[0][0] == "AdamOpto!I14"
    assert session.updated[1][0] == "AdamOpto!J14"


def test_clear_players_calculates_range():
    sheet, session = _make_service()

    sheet.clear_players(3, SheetNames.ADAM_OPTO, SheetRanges.IGNORED_CLEAR_START)

    assert session.cleared == ["AdamOpto!I15:I17"]


def test_write_lineups_passes_analysis_to_domain_builder(monkeypatch: pytest.MonkeyPatch):
    sheet, session = _make_service()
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
    assert session.updated[0] == ("AdamOpto!A1", {"values": [["Rendered"]]})


def test_write_lineups_uses_default_range():
    sheet, session = _make_service()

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

    assert session.updated[0][0] == "AdamOpto!A1"


def test_add_last_updated_timestamp_writes_cell():
    sheet, session = _make_service()

    sheet.add_last_updated_timestamp(sheet_name=SheetNames.ADAM_OPTO, cell=SheetRanges.LAST_UPDATED_CELL)

    assert session.updated[0][0] == "AdamOpto!A1"


def test_build_dfs_sheet_service_uses_injected_session():
    session = FakeSession()
    sheet = build_dfs_sheet_service(session=session, spreadsheet_id="sheet-id", now=lambda: FIXED_NOW)

    sheet.write_values_to_sheet_range([["X"]], "A1", sheet_name="Sheet1")

    assert session.updated[0][0] == "Sheet1!A1"


def test_make_sheet_client_retries_transient_sheets_errors():
    client = make_sheet_client(spreadsheet_id="sheet-id", session=FakeSession())

    assert client.num_retries == SHEETS_NUM_RETRIES == 5


@pytest.mark.parametrize("spreadsheet_id", [None, ""])
def test_build_dfs_sheet_service_requires_spreadsheet_id(spreadsheet_id):
    with pytest.raises(ValueError, match="SPREADSHEET_ID"):
        build_dfs_sheet_service(session=FakeSession(), spreadsheet_id=spreadsheet_id, now=lambda: FIXED_NOW)
