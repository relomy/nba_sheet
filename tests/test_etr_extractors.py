import json

from bs4 import BeautifulSoup

from nba_sheet.services.implementations.etr.extract_html import extract_html_rows
from nba_sheet.services.implementations.etr.extract_json import (
    ProjectionsNotAvailable,
    extract_json_rows,
)


def test_extract_html_rows_basic_table() -> None:
    html = """
    <div id="projections">
      <table>
        <thead><tr><th>Name</th><th>Team</th><th>DK Salary</th></tr></thead>
        <tbody>
          <tr><td>Player A</td><td>jac</td><td>$7,200</td></tr>
        </tbody>
      </table>
    </div>
    """
    soup = BeautifulSoup(html, "html.parser")
    rows = extract_html_rows(soup)
    assert rows is not None
    assert rows[0] == ["Name", "Team", "DK Salary"]
    assert rows[1][1] == "JAX"
    assert rows[1][2] == "7200"


def test_extract_json_rows_dataset() -> None:
    payload = {
        "rows": [
            {"player": "Player A", "team": "jac", "salary": "7200", "fpts": 33.2},
        ]
    }
    script = f"<script>window.PROJECTION_DATASET_123 = JSON.parse(`{json.dumps(payload)}`)</script>"
    soup = BeautifulSoup(script, "html.parser")
    rows = extract_json_rows(soup)
    assert rows is not None
    header = rows[0]
    assert "DK Points" in header
    assert rows[1][header.index("Team")] == "JAX"
    assert rows[1][header.index("DK Salary")] == "7200"


def test_extract_json_rows_message_only() -> None:
    payload = {"rows": [{"message": "not ready"}]}
    script = f"<script>window.PROJECTION_DATASET_1 = JSON.parse(`{json.dumps(payload)}`)</script>"
    soup = BeautifulSoup(script, "html.parser")
    try:
        extract_json_rows(soup)
        raise AssertionError("Expected ProjectionsNotAvailable")
    except ProjectionsNotAvailable:
        assert True


def test_extract_json_rows_rejects_malformed_dataset_row() -> None:
    payload = {"rows": [None]}
    script = f"<script>window.PROJECTION_DATASET_1 = JSON.parse({json.dumps(json.dumps(payload))})</script>"
    assert extract_json_rows(BeautifulSoup(script, "html.parser")) is None


def test_extract_json_rows_fallback_players() -> None:
    blob = {"players": [{"name": "Player B", "team": "JAC", "fpts": 20.5}]}
    script = f"<script>{json.dumps(blob)}</script>"
    soup = BeautifulSoup(script, "html.parser")
    rows = extract_json_rows(soup)
    assert rows is not None
    header = rows[0]
    assert "DK Points" in header
    assert rows[1][header.index("Team")] == "JAX"
