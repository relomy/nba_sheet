from nba_sheet.services.lineup_comparison_handler import generate_change_summary
from nba_sheet.services.lineup_handler import process_lineups
from nba_sheet.services.player_deltas_service import (
    PlayerDeltas,
    save_projection_data,
    update_and_get_player_deltas,
)
from nba_sheet.services.types import OptimalLineups


def test_lineup_deltas_generate_changes(temp_lineup_file, temp_metric_cache) -> None:
    mock_etr_data = {
        "Player A": {"DK Points": 30.0, "Minutes": 34.0},
        "Player G": {"DK Points": 31.0, "Minutes": 36.0},
        "Player D": {"DK Points": 25.0, "Minutes": 30.0},
        "Player H": {"DK Points": 24.5, "Minutes": 32.0},
        "Player E": {"DK Points": 45.0, "Minutes": 33.0},
    }
    mock_flabs_data = {
        "Player C": {"DK Points": 25.0, "Minutes": 30.0},
        "Player H": {"DK Points": 24.5, "Minutes": 32.0},
    }
    mock_avg_data = {
        "Player E": {"Avg DK Points": 45.0, "Minutes": 33.0},
    }
    save_projection_data("ETR DK Points", mock_etr_data)
    save_projection_data("FL DK Points", mock_flabs_data)
    save_projection_data("Averaged DK Points", mock_avg_data)

    mock_old_lineups = {
        "ETR DK Points": {
            "Lineup": [
                {
                    "Name": "Player A",
                    "Position": "PG",
                    "Team": "Team1",
                    "Salary": 5000,
                    "ETR DK Points": 30.0,
                    "Minutes": 34.0,
                },
                {
                    "Name": "Player G",
                    "Position": "SG",
                    "Team": "Team2",
                    "Salary": 5800,
                    "ETR DK Points": 31.0,
                    "Minutes": 36.0,
                },
            ],
            "Total Salary": 10800,
            "Total ETR DK Points": 61.0,
        },
        "FL DK Points": {
            "Lineup": [
                {
                    "Name": "Player D",
                    "Position": "PF",
                    "Team": "Team4",
                    "Salary": 7000,
                    "FL DK Points": 25.0,
                    "Minutes": 30.0,
                },
                {
                    "Name": "Player H",
                    "Position": "C",
                    "Team": "Team7",
                    "Salary": 6400,
                    "FL DK Points": 24.5,
                    "Minutes": 32.0,
                },
            ],
            "Total Salary": 13400,
            "Total FL DK Points": 49.5,
        },
        "Averaged DK Points": {
            "Lineup": [
                {
                    "Name": "Player E",
                    "Position": "SF",
                    "Team": "Team5",
                    "Salary": 8000,
                    "Averaged DK Points": 45.0,
                    "Minutes": 33.0,
                }
            ],
            "Total Salary": 8000,
            "Total Averaged DK Points": 45.0,
        },
    }
    process_lineups(mock_old_lineups)

    mock_new_lineups: OptimalLineups = {
        "ETR DK Points": {
            "Lineup": [
                {
                    "Name": "Player A",
                    "Position": "PG",
                    "Team": "Team1",
                    "Salary": 5000,
                    "DK Points": 30.0,
                    "Minutes": 34.0,
                },
                {
                    "Name": "Player B",
                    "Position": "SG",
                    "Team": "Team2",
                    "Salary": 6000,
                    "DK Points": 29.5,
                    "Minutes": 32.0,
                },
            ],
            "Total Salary": 11000,
            "Total DK Points": 59.5,
        },
        "FL DK Points": {
            "Lineup": [
                {
                    "Name": "Player C",
                    "Position": "PF",
                    "Team": "Team3",
                    "Salary": 6800,
                    "DK Points": 25.0,
                    "Minutes": 30.0,
                }
            ],
            "Total Salary": 6800,
            "Total DK Points": 25.0,
        },
        "Averaged DK Points": {
            "Lineup": [
                {
                    "Name": "Player E",
                    "Position": "SF",
                    "Team": "Team5",
                    "Salary": 8000,
                    "DK Points": 50.0,
                    "Minutes": 38.0,
                }
            ],
            "Total Salary": 8000,
            "Total DK Points": 50.0,
        },
    }

    delta_metric_map = {
        "ETR DK Points": "ETR DK Points",
        "FL DK Points": "FL DK Points",
        "Averaged DK Points": "Averaged DK Points",
    }
    for metric, lineup_data in mock_new_lineups.items():
        delta_metric = delta_metric_map[metric]
        deltas = update_and_get_player_deltas(lineup_data["Lineup"], delta_metric)
        for player in lineup_data["Lineup"]:
            delta = deltas.get(player["Name"], PlayerDeltas())
            player["delta_points"] = delta.points
            player["delta_minutes"] = delta.minutes
            if "DK Points" in player:
                player[metric] = player.pop("DK Points")
        if "Total " + delta_metric in lineup_data:
            lineup_data["Total " + metric] = lineup_data.pop("Total " + delta_metric)

    changes = process_lineups(mock_new_lineups)
    assert changes
    message = generate_change_summary(changes)
    assert "Opto changed" in message
