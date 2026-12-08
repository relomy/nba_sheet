from nba_sheet.services.dfs_sheet_domain import build_lineup_values, build_player_list_values
from nba_sheet.services.types import EtrTopNAnalysis, OptimalLineups


def test_build_player_list_values():
    assert build_player_list_values(["Alice", "Bob"]) == [
        ["Name"],
        ["Alice"],
        ["Bob"],
    ]


def test_build_lineup_values():
    optimal_lineups: OptimalLineups = {
        "DK Points": {
            "Lineup": [
                {
                    "Name": "B",
                    "Position": "SG",
                    "Team": "T2",
                    "Salary": 2000,
                    "DK Points": 10,
                    "Game": "G1",
                    "Tipoff (ET)": "7:00",
                },
                {
                    "Name": "A",
                    "Position": "PG",
                    "Team": "T1",
                    "Salary": 3000,
                    "DK Points": 20,
                    "Game": "G1",
                    "Tipoff (ET)": "7:00",
                },
            ],
            "Total Salary": 5000,
            "Total DK Points": 30,
        }
    }

    assert build_lineup_values(optimal_lineups) == [
        [
            "Name",
            "Position",
            "Team",
            "Salary",
            "DK Points",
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


def test_build_lineup_values_appends_etr_topn_analysis_block():
    optimal_lineups: OptimalLineups = {
        "ETR DK Points": {
            "Lineup": [
                {
                    "Name": "Alpha PG",
                    "Position": "PG",
                    "Team": "A",
                    "Salary": 6000,
                    "ETR DK Points": 35.5,
                    "Game": "A@B",
                    "Tipoff (ET)": "7:00",
                },
                {
                    "Name": "Beta SG",
                    "Position": "SG",
                    "Team": "B",
                    "Salary": 5500,
                    "ETR DK Points": 31.0,
                    "Game": "A@B",
                    "Tipoff (ET)": "7:00",
                },
            ],
            "Total Salary": 11500,
            "Total ETR DK Points": 66.5,
        }
    }
    etr_topn_analysis: EtrTopNAnalysis = {
        "requested_count": 5,
        "found_count": 4,
        "min_lineup_diff": 2,
        "must_have_min_appearances": 3,
        "core_locks": ["Alpha PG"],
        "must_haves": ["Beta SG"],
        "strong_pool": ["Gamma SF"],
        "exposures": [
            {
                "name": "Alpha PG",
                "team": "A",
                "position": "PG/SG",
                "appearances": 4,
                "exposure_pct": 100.0,
                "avg_points": 35.5,
            },
            {
                "name": "Beta SG",
                "team": "B",
                "position": "SG",
                "appearances": 3,
                "exposure_pct": 75.0,
                "avg_points": 31.0,
            },
        ],
        "ranked_lineups": [
            {
                "Lineup": [],
                "Total Salary": 50000,
                "Total ETR DK Points": 302.5,
            },
            {
                "Lineup": [],
                "Total Salary": 49800,
                "Total ETR DK Points": 298.0,
            },
        ],
        "warning": "Requested 5 ETR Top-N lineups but found 4.",
    }

    assert build_lineup_values(optimal_lineups, etr_topn_analysis=etr_topn_analysis) == [
        ["Name", "Position", "Team", "Salary", "ETR DK Points", "Game", "Tipoff (ET)"],
        ["Alpha PG", "PG", "A", 6000, 35.5, "A@B", "7:00"],
        ["Beta SG", "SG", "B", 5500, 31.0, "A@B", "7:00"],
        ["Total", "", "", 11500, 66.5, "", ""],
        [],
        ["ETR Top-N Analysis", "4 of 5 lineups found"],
        ["Settings", "Min lineup diff: 2 | Must-have threshold: 3"],
        ["Core", "Alpha PG"],
        ["Must-Have", "Beta SG"],
        ["Strong Pool", "Gamma SF"],
        ["Warning", "Requested 5 ETR Top-N lineups but found 4."],
        [],
        ["Player", "Team", "Pos", "Appearances", "Exposure %", "Avg ETR DK Points"],
        ["Alpha PG", "A", "PG/SG", 4, 100.0, 35.5],
        ["Beta SG", "B", "SG", 3, 75.0, 31.0],
        [],
        ["Rank", "Total Points", "Salary"],
        [1, 302.5, 50000],
        [2, 298.0, 49800],
    ]
