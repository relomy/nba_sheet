from dfs_common import sheets as common_sheets
from services import google_sheets_service
from services.google_sheets_service import Sheet


def test_sheet_basic_calls(monkeypatch):
    tracker = {}

    def fake_write(self, values, cell_range, value_input_option="USER_ENTERED"):
        tracker["write"] = {
            "spreadsheetId": self.spreadsheet_id,
            "range": cell_range,
            "valueInputOption": value_input_option,
            "values": values,
        }

    def fake_clear(self, cell_range):
        tracker["clear"] = {"spreadsheetId": self.spreadsheet_id, "range": cell_range}

    def fake_get(self, cell_range):
        tracker["get"] = {"spreadsheetId": self.spreadsheet_id, "range": cell_range}
        return [["A1", "B1"]]

    monkeypatch.setattr(common_sheets.SheetClient, "write_values", fake_write)
    monkeypatch.setattr(common_sheets.SheetClient, "clear_range", fake_clear)
    monkeypatch.setattr(common_sheets.SheetClient, "get_values", fake_get)
    monkeypatch.setattr(
        common_sheets.SheetClient, "service", property(lambda self: "service")
    )
    monkeypatch.setattr(google_sheets_service, "get_first_sheet_name", lambda service, sid: "Sheet1")

    sheet = Sheet("spreadsheet-id")

    assert sheet.default_sheet_name == "Sheet1"
    sheet.write_values_to_sheet_range([["a"]], "A1")
    sheet.clear_sheet_range("A1")
    values = sheet.get_values_from_range("A1")

    assert tracker["write"]["spreadsheetId"] == "spreadsheet-id"
    assert tracker["clear"]["range"] == "Sheet1!A1"
    assert tracker["get"]["range"] == "Sheet1!A1"
    assert values == [["A1", "B1"]]
