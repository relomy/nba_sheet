from nba_sheet.services.implementations.etr.parser import EtrParser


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
    html = (
        '<div class="nba-dfs-projections" '
        'data-updated-at="2026-01-01T12:00:00+0000"></div>'
    )
    parser = EtrParser()
    updated = parser.parse_projections_last_updated(html)
    assert updated is not None
