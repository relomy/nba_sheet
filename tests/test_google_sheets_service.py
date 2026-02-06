from services.google_sheets_service import Sheet


class _Result:
    def __init__(self, data):
        self._data = data

    def execute(self):
        return self._data


class _Values:
    def __init__(self, tracker):
        self.tracker = tracker

    def update(self, **kwargs):
        self.tracker["update"] = kwargs
        return _Result({"updatedRange": kwargs["range"], "updatedCells": 3})

    def clear(self, **kwargs):
        self.tracker["clear"] = kwargs
        return _Result({"clearedRange": kwargs["range"]})

    def get(self, **kwargs):
        self.tracker["get"] = kwargs
        return _Result({"values": [["A1", "B1"]]})


class _Spreadsheets:
    def __init__(self, tracker):
        self.tracker = tracker

    def get(self, **kwargs):
        self.tracker["get_sheet"] = kwargs
        return _Result({"sheets": [{"properties": {"title": "Sheet1"}}]})

    def values(self):
        return _Values(self.tracker)


class _Service:
    def __init__(self, tracker):
        self.tracker = tracker

    def spreadsheets(self):
        return _Spreadsheets(self.tracker)


def test_sheet_basic_calls(monkeypatch):
    tracker = {}

    def fake_setup(self):
        return _Service(tracker)

    monkeypatch.setattr(Sheet, "setup_service", fake_setup)
    monkeypatch.setattr(Sheet, "get_first_sheet_name", lambda self: "Sheet1")
    sheet = Sheet("spreadsheet-id")
    sheet._client._service = _Service(tracker)

    assert sheet.default_sheet_name == "Sheet1"
    sheet.write_values_to_sheet_range([["a"]], "A1")
    sheet.clear_sheet_range("A1")
    values = sheet.get_values_from_range("A1")

    assert tracker["update"]["spreadsheetId"] == "spreadsheet-id"
    assert tracker["clear"]["range"] == "Sheet1!A1"
    assert values == [["A1", "B1"]]
