from datetime import datetime
from unittest.mock import Mock, patch

from nba_sheet.services.implementations.fantasylabs.flabs_parser import FlabsParser
from nba_sheet.services.projections.provider_normalizer import normalize_projection_table
from nba_sheet.services.projections_pipeline import process_flabs_projections, write_flabs_sheet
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


def test_flabs_csv_with_none_fields_reaches_flabs_sheet_with_blank_tipoff():
    csv_bytes = b"PlayerName,Team,Opp,Position,Minutes,FantasyPointsDraftKings\nPlayer A,LAL,BOS,PG,30,20\n"
    flabs_dict = normalize_projection_table(FlabsParser().parse(FlabsParser.read_csv_bytes(csv_bytes)))
    etr_dict: ProjectionTable = {"Player A": {"Team": "LAL", "DK Salary": "10,000", "DK Position": "PG"}}
    sheet = Mock()

    with patch("nba_sheet.services.projections_pipeline.resolve_flabs_names", side_effect=lambda d, *_a, **_k: d):
        result, _ = process_flabs_projections(flabs_dict, etr_dict, etr_dict, True, {}, {})
    write_flabs_sheet(sheet, result)

    values = sheet.write_values_to_sheet_range.call_args.args[0]
    assert values[1] == ["LAL", "Player A", "PG", "10,000", 30.0, 20.0, 2.0, "", ""]
