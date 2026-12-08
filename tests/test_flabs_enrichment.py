from datetime import datetime
from unittest.mock import patch

from nba_sheet.services.projections_pipeline import process_flabs_projections
from nba_sheet.services.types import ProjectionTable


def test_process_flabs_projections_fallback_to_all_dict():
    # Sample ETR main slate data (filtered)
    data_dict: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "DK Salary": "10000",
            "DK Position": "PG",
            "Minutes": "30",
            "DK Points": "20.0",
        }
    }

    # Sample full ETR data (including off-slate players)
    etr_all_dict: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "DK Salary": "10000",
            "DK Position": "PG",
            "Minutes": "30",
            "DK Points": "20.0",
        },
        "Wendell Carter Jr.": {
            "Team": "ORL",  # Assuming not in main slate
            "DK Salary": "8000",
            "DK Position": "C",
            "Minutes": "25",
            "DK Points": "15.0",
        },
    }

    # Sample FLabs data
    flabs_dict: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "Minutes": 30.0,
            "DK Points": 20.0,
        },
        "Wendell Carter Jr.": {
            "Team": "ORL",
            "Minutes": 25.0,
            "DK Points": 15.0,
        },
    }

    team_tipoffs = {
        "LAL": datetime.fromisoformat("2026-01-18T20:00:00+00:00"),
        "ORL": datetime.fromisoformat("2026-01-18T19:00:00+00:00"),
    }
    team_matchups = {"LAL": "LAL vs BOS", "ORL": "ORL vs MIA"}

    with patch("nba_sheet.services.projections_pipeline.resolve_flabs_names", return_value=flabs_dict):
        result, _ = process_flabs_projections(flabs_dict, data_dict, etr_all_dict, True, team_tipoffs, team_matchups)

    # Player A should be included with salary from data_dict
    assert "Player A" in result
    assert result["Player A"]["DK Salary"] == "10000"

    # Wendell Carter Jr. should be included with salary from etr_all_dict (fallback)
    assert "Wendell Carter Jr." in result
    assert result["Wendell Carter Jr."]["DK Salary"] == "8000"

    # Check other fields are enriched
    assert result["Wendell Carter Jr."]["Position"] == "C"
    assert result["Wendell Carter Jr."]["Game"] == "ORL vs MIA"


def test_process_flabs_projections_no_fallback_if_in_main():
    # Sample ETR main slate data (filtered)
    data_dict: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "DK Salary": "10000",
            "DK Position": "PG",
            "Minutes": "30",
            "DK Points": "20.0",
        },
        "Wendell Carter Jr.": {
            "Team": "ORL",
            "DK Salary": "8000",
            "DK Position": "C",
            "Minutes": "25",
            "DK Points": "15.0",
        },
    }

    # Sample full ETR data
    etr_all_dict: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "DK Salary": "10000",
            "DK Position": "PG",
            "Minutes": "30",
            "DK Points": "20.0",
        },
        "Wendell Carter Jr.": {
            "Team": "ORL",
            "DK Salary": "8000",
            "DK Position": "C",
            "Minutes": "25",
            "DK Points": "15.0",
        },
    }

    # Sample FLabs data
    flabs_dict: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "Minutes": 30.0,
            "DK Points": 20.0,
        },
        "Wendell Carter Jr.": {
            "Team": "ORL",
            "Minutes": 25.0,
            "DK Points": 15.0,
        },
    }

    team_tipoffs = {
        "LAL": datetime.fromisoformat("2026-01-18T20:00:00+00:00"),
        "ORL": datetime.fromisoformat("2026-01-18T19:00:00+00:00"),
    }
    team_matchups = {"LAL": "LAL vs BOS", "ORL": "ORL vs MIA"}

    with patch("nba_sheet.services.projections_pipeline.resolve_flabs_names", return_value=flabs_dict):
        result, _ = process_flabs_projections(flabs_dict, data_dict, etr_all_dict, True, team_tipoffs, team_matchups)

    # Should use data_dict (main slate) since Wendell is in it
    assert result["Wendell Carter Jr."]["DK Salary"] == "8000"
