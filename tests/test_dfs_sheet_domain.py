from services.dfs_sheet_domain import build_lineup_values, build_player_list_values
from services.pipeline_types import OptimalLineups


def test_build_player_list_values():
    assert build_player_list_values(["Alice", "Bob"]) == [
        ["Name"],
        ["Alice"],
        ["Bob"],
    ]


def test_build_lineup_values():
    optimal_lineups: OptimalLineups = {
        "FPTS": {
            "Lineup": [
                {
                    "Name": "B",
                    "Position": "SG",
                    "Team": "T2",
                    "Salary": 2000,
                    "FPTS": 10,
                    "Game": "G1",
                    "Tipoff (ET)": "7:00",
                },
                {
                    "Name": "A",
                    "Position": "PG",
                    "Team": "T1",
                    "Salary": 3000,
                    "FPTS": 20,
                    "Game": "G1",
                    "Tipoff (ET)": "7:00",
                },
            ],
            "Total Salary": 5000,
            "Total FPTS": 30,
        }
    }

    assert build_lineup_values(optimal_lineups) == [
        [
            "Name",
            "Position",
            "Team",
            "Salary",
            "FPTS",
            "Game",
            "Tipoff (ET)",
        ],
        ["A", "PG", "T1", 3000, 20, "G1", "7:00"],
        ["B", "SG", "T2", 2000, 10, "G1", "7:00"],
        ["Total", "", "", 5000, 30, "", ""],
        [],
    ]
