from services.google_sheets_service import Sheet
from services.implementations.dfs_dk_sheet import DfsDkSheet
from services.sheet_config import SheetNames, SheetRanges


def _stub_sheet(monkeypatch):
    monkeypatch.setattr(Sheet, "setup_service", lambda self: None)
    monkeypatch.setattr(Sheet, "get_first_sheet_name", lambda self: "Sheet1")


def test_write_ignored_players_calls_clear_then_write(monkeypatch):
    _stub_sheet(monkeypatch)
    calls = []
    sheet = DfsDkSheet("sheet-id")

    monkeypatch.setattr(
        sheet,
        "clear_players",
        lambda num_rows, sheet_name, starting_cell: calls.append(
            ("clear", num_rows, sheet_name, starting_cell)
        ),
    )
    monkeypatch.setattr(
        sheet,
        "write_values_to_sheet_range",
        lambda values, cell_range, sheet_name=None: calls.append(
            ("write", values, cell_range, sheet_name)
        ),
    )

    sheet.write_ignored_players(["P1", "P2"])

    assert calls == [
        (
            "clear",
            SheetRanges.PLAYER_LIST_ROWS,
            SheetNames.ADAM_OPTO,
            SheetRanges.IGNORED_CLEAR_START,
        ),
        (
            "write",
            [["Name"], ["P1"], ["P2"]],
            SheetRanges.IGNORED_WRITE_START,
            SheetNames.ADAM_OPTO,
        ),
    ]


def test_write_required_players_calls_clear_then_write(monkeypatch):
    _stub_sheet(monkeypatch)
    calls = []
    sheet = DfsDkSheet("sheet-id")

    monkeypatch.setattr(
        sheet,
        "clear_players",
        lambda num_rows, sheet_name, starting_cell: calls.append(
            ("clear", num_rows, sheet_name, starting_cell)
        ),
    )
    monkeypatch.setattr(
        sheet,
        "write_values_to_sheet_range",
        lambda values, cell_range, sheet_name=None: calls.append(
            ("write", values, cell_range, sheet_name)
        ),
    )

    sheet.write_required_players(["P3"])

    assert calls == [
        (
            "clear",
            SheetRanges.PLAYER_LIST_ROWS,
            SheetNames.ADAM_OPTO,
            SheetRanges.REQUIRED_CLEAR_START,
        ),
        (
            "write",
            [["Name"], ["P3"]],
            SheetRanges.REQUIRED_WRITE_START,
            SheetNames.ADAM_OPTO,
        ),
    ]


def test_get_ignored_players_reads_expected_range(monkeypatch):
    _stub_sheet(monkeypatch)
    calls = []
    sheet = DfsDkSheet("sheet-id")

    def fake_get(cell_range, sheet_name=None):
        calls.append((cell_range, sheet_name))
        return [["X"], ["Y"]]

    monkeypatch.setattr(sheet, "get_values_from_range", fake_get)

    result = sheet.get_ignored_players()

    assert result == ["X", "Y"]
    assert calls == [(SheetRanges.IGNORED_READ_RANGE, SheetNames.ADAM_OPTO)]


def test_get_required_players_reads_expected_range(monkeypatch):
    _stub_sheet(monkeypatch)
    calls = []
    sheet = DfsDkSheet("sheet-id")

    def fake_get(cell_range, sheet_name=None):
        calls.append((cell_range, sheet_name))
        return [["A"]]

    monkeypatch.setattr(sheet, "get_values_from_range", fake_get)

    result = sheet.get_required_players()

    assert result == ["A"]
    assert calls == [(SheetRanges.REQUIRED_READ_RANGE, SheetNames.ADAM_OPTO)]
