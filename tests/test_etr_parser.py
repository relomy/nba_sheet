import json

import pytest

from nba_sheet.services.implementations.etr.parser import EtrParser


def test_parse_current_etr_json_string_literal() -> None:
    payload = {
        "rows": [
            {
                "player": 'Player "A" \\ Café',
                "team": "BOS",
                "position": "PG/SG",
                "salary": 5400,
                "fpts": 30.1,
                "ceiling": 37.8,
                "ownership": 57.8,
                "site": "DK",
                "slate": "MAIN",
                "scenario": "Default",
                "isDefault": True,
            }
        ]
    }
    player = payload["rows"][0]
    payload["rows"].extend(
        [
            {**player, "site": "FD", "fpts": 99},
            {**player, "scenario": "Alternate", "isDefault": False, "fpts": 100},
            {**player, "slate": "NIGHT", "fpts": 101},
        ]
    )
    html = f"<script>window.PROJECTION_DATASET_1083680 = JSON.parse({json.dumps(json.dumps(payload))});</script>"

    rows = EtrParser().parse_etr_data(html)
    assert len(rows) == 2
    record = dict(zip(rows[0], rows[1], strict=False))
    assert record["Name"] == 'Player "A" \\ Café'
    assert record["Team"] == "BOS"
    assert record["DK Position"] == "PG/SG"
    assert record["DK Salary"] == "5400"
    assert record["DK Points"] == "30.1"
    assert record["DK Ceiling"] == "37.8"
    assert record["DK Own"] == "57.8"


def test_parse_etr_data_json_path() -> None:
    html = """
    <script>
    window.PROJECTION_DATASET_123 = JSON.parse(
        `{"rows":[{"player":"A","team":"JAC","salary":"7200","fpts":25.5,"site":"DK","slate":"MAIN","isDefault":true}]}`
    )
    </script>
    """
    parser = EtrParser()
    rows = parser.parse_etr_data(html)
    assert rows
    assert rows[0][0] == "Name"
    assert rows[1][rows[0].index("Team")] == "JAX"


def test_parse_etr_data_message_only_returns_empty() -> None:
    html = """
    <script>
    window.PROJECTION_DATASET_1 = JSON.parse(`{"rows":[{"message":"not ready"}]}`)
    </script>
    """
    parser = EtrParser()
    assert parser.parse_etr_data(html) == []


def test_parse_etr_data_html_fallback() -> None:
    html = """
    <div class="nba-dfs-projections">
      <table>
        <thead><tr><th>Name</th><th>Team</th></tr></thead>
        <tbody><tr><td>Player A</td><td>AAA</td></tr></tbody>
      </table>
    </div>
    """
    parser = EtrParser()
    rows = parser.parse_etr_data(html)
    assert rows[1][0] == "Player A"


def test_parse_injury_table() -> None:
    html = """
    <table aria-label="NBA Injuries">
      <thead><tr><th>Player</th><th>Status</th></tr></thead>
      <tbody><tr><td>Player A</td><td>Out</td></tr></tbody>
    </table>
    """
    parser = EtrParser()
    injuries = parser.parse_injury_table(html)
    assert injuries["Player A"]["Status"] == "Out"


def test_parse_projections_last_updated() -> None:
    html = '<div class="nba-dfs-projections" data-updated-at="2026-01-01T12:00:00+0000"></div>'
    parser = EtrParser()
    updated = parser.parse_projections_last_updated(html)
    assert updated is not None


def test_parse_etr_data_reads_dataset_inside_html_comment() -> None:
    payload = {
        "rows": [
            {
                "player": "Commented Player",
                "team": "BOS",
                "position": "PG",
                "salary": 5400,
                "fpts": 30.1,
                "ceiling": 37.8,
                "ownership": 57.8,
                "site": "DK",
                "slate": "MAIN",
                "scenario": "Default",
                "isDefault": True,
            }
        ]
    }
    html = (
        '<html><body><!--<script type="text/javascript">'
        f"window.PROJECTION_DATASET_1 = JSON.parse({json.dumps(json.dumps(payload))});"
        "</script>--></body></html>"
    )

    rows = EtrParser().parse_etr_data(html)
    assert len(rows) == 2
    assert dict(zip(rows[0], rows[1], strict=False))["Name"] == "Commented Player"


def test_live_generic_projection_outweighs_commented_message() -> None:
    live = {"players": [{"name": "Live Player", "fpts": 32.5, "isDefault": True}]}
    message = {"rows": [{"message": "not ready"}]}
    html = (
        f"<script>{json.dumps(live)}</script>"
        f"<!--<script>window.PROJECTION_DATASET_1 = JSON.parse(`{json.dumps(message)}`)</script>-->"
    )

    rows = EtrParser().parse_etr_data(html)

    assert len(rows) == 2
    record = dict(zip(rows[0], rows[1], strict=False))
    assert (record["Name"], record["DK Points"]) == ("Live Player", "32.5")


def test_parse_injury_table_raises_on_row_header_length_mismatch() -> None:
    html = """
    <table aria-label="NBA Injuries">
      <thead><tr><th>Player</th><th>Status</th><th>Note</th></tr></thead>
      <tbody><tr><td>Player A</td><td>Out</td></tr></tbody>
    </table>
    """
    with pytest.raises(ValueError, match="Player A.*2 cells.*3 columns"):
        EtrParser().parse_injury_table(html)
