from nba_sheet.services.dfs_sheet_domain import build_lineup_values, build_player_list_values
from nba_sheet.services.types import OptimalLineups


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


def test_build_lineup_values_snapshot_multi_metric():
    optimal_lineups: OptimalLineups = {
        "ETR DK Points": {
            "Lineup": [
                {
                    "Name": "SG A",
                    "Position": "SG",
                    "Team": "T2",
                    "Salary": 4200,
                    "ETR DK Points": 22.0,
                    "Game": "T2@T1",
                    "Tipoff (ET)": "7:30",
                },
                {
                    "Name": "PG A",
                    "Position": "PG",
                    "Team": "T1",
                    "Salary": 5100,
                    "ETR DK Points": 26.5,
                    "Game": "T2@T1",
                    "Tipoff (ET)": "7:30",
                },
            ],
            "Total Salary": 9300,
            "Total ETR DK Points": 48.5,
        },
        "FL DK Points": {
            "Lineup": [
                {
                    "Name": "PG B",
                    "Position": "PG",
                    "Team": "T3",
                    "Salary": 6000,
                    "FL DK Points": 31.0,
                    "Game": "T3@T4",
                    "Tipoff (ET)": "8:00",
                }
            ],
            "Total Salary": 6000,
            "Total FL DK Points": 31.0,
        },
    }

    assert build_lineup_values(optimal_lineups) == [
        ["Name", "Position", "Team", "Salary", "ETR DK Points", "Game", "Tipoff (ET)"],
        ["PG A", "PG", "T1", 5100, 26.5, "T2@T1", "7:30"],
        ["SG A", "SG", "T2", 4200, 22.0, "T2@T1", "7:30"],
        ["Total", "", "", 9300, 48.5, "", ""],
        [],
        ["Name", "Position", "Team", "Salary", "FL DK Points", "Game", "Tipoff (ET)"],
        ["PG B", "PG", "T3", 6000, 31.0, "T3@T4", "8:00"],
        ["Total", "", "", 6000, 31.0, "", ""],
        [],
    ]
