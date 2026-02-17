from typing import Any, Dict, List

from nba_sheet.services.player_deltas_service import (
    save_etr_player_data,
    update_and_get_player_deltas,
)


def test_update_and_get_player_deltas(temp_metric_cache) -> None:
    mock_initial_players: List[Dict[str, Any]] = [
        {
            "Name": "Player A",
            "Position": "PG",
            "Team": "Team1",
            "Salary": 5000,
            "DK Points": 30.0,
            "Minutes": 35.0,
        },
        {
            "Name": "Player B",
            "Position": "SG",
            "Team": "Team2",
            "Salary": 5500,
            "DK Points": 32.0,
            "Minutes": 36.0,
        },
        {
            "Name": "Player C",
            "Position": "SF",
            "Team": "Team3",
            "Salary": 6200,
            "DK Points": 33.0,
            "Minutes": 34.0,
        },
    ]

    save_etr_player_data({str(p["Name"]): p for p in mock_initial_players})

    mock_updated_players: List[Dict[str, Any]] = [
        {
            "Name": "Player A",
            "Position": "PG",
            "Team": "Team1",
            "Salary": 5000,
            "DK Points": 32.5,
            "Minutes": 36.5,
        },
        {
            "Name": "Player B",
            "Position": "SG",
            "Team": "Team2",
            "Salary": 5500,
            "DK Points": 30.5,
            "Minutes": 34.0,
        },
        {
            "Name": "Player C",
            "Position": "SF",
            "Team": "Team3",
            "Salary": 6200,
            "DK Points": 33.0,
            "Minutes": 35.0,
        },
        {
            "Name": "Player D",
            "Position": "PF",
            "Team": "Team4",
            "Salary": 7000,
            "DK Points": 28.0,
            "Minutes": 30.0,
        },
    ]

    deltas = update_and_get_player_deltas(mock_updated_players, "DK Points")
    assert deltas["Player A"].points
    assert deltas["Player B"].points
