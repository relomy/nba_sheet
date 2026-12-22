import pytest

from nba_sheet.services.projections.provider_normalizer import (
    normalize_projection_record,
    normalize_projection_table,
)
from nba_sheet.services.types import ProjectionRecord, ProjectionTable


def test_normalize_projection_record_preserves_etr_fields() -> None:
    record = {
        "Name": "Player A",
        "Team": "LAL",
        "DK Position": "PG/SG",
        "YPosition": "PG/SG/G/UTIL",
        "DK Salary": "8,500",
        "Minutes": "34.5",
        "DK Points": "45.2",
        "DK Ceiling": "58.0",
        "DK Own": "18.4",
        "Game": "LAL@BOS",
        "Tipoff (ET)": "2026-02-08 19:30",
        "site": "DK",
        "slateId": "12345678",
    }

    normalized = normalize_projection_record(record, player_name="Player A")

    assert normalized["Name"] == "Player A"
    assert normalized["Team"] == "LAL"
    assert normalized["DK Position"] == "PG/SG"
    assert normalized["YPosition"] == "PG/SG/G/UTIL"
    assert normalized["DK Salary"] == "8,500"
    assert normalized["Minutes"] == 34.5
    assert normalized["DK Points"] == 45.2
    assert normalized["DK Ceiling"] == 58.0
    assert normalized["DK Own"] == 18.4
    assert normalized["Game"] == "LAL@BOS"
    assert (normalized["Tipoff (ET)"], normalized["site"], normalized["slateId"]) == (
        "2026-02-08 19:30",
        "DK",
        "12345678",
    )


def test_normalize_projection_record_fills_defaults() -> None:
    record = {
        "Team": "NYK",
        "DK Position": "SF",
        "Minutes": "",
        "DK Points": "",
    }

    normalized = normalize_projection_record(record, player_name="Player B")

    assert normalized["Name"] == "Player B"
    assert normalized["Team"] == "NYK"
    assert normalized["DK Position"] == "SF"
    assert normalized["DK Salary"] == "0"
    assert normalized["Salary"] == 0
    assert normalized["Minutes"] == 0.0
    assert normalized["DK Points"] == 0.0
    assert normalized["Game"] == ""
    assert normalized["Tipoff (ET)"] == ""


def test_normalize_projection_record_replaces_flabs_none_fields_with_defaults() -> None:
    record: ProjectionRecord = {
        "Team": "NYK",
        "DK Position": "SF",
        "DK Salary": None,
        "Minutes": 30.0,
        "DK Points": 25.5,
        "DK Ceiling": None,
        "DK Own": None,
        "Game": "NYK@BOS",
        "Tipoff (ET)": None,
    }

    normalized = normalize_projection_record(record, player_name="Player D")

    assert normalized["DK Salary"] == "0"
    assert normalized["Salary"] == 0
    assert normalized["DK Ceiling"] == 0.0
    assert normalized["DK Own"] == 0.0
    assert normalized["Tipoff (ET)"] == ""


def test_normalize_projection_table_uses_key_as_name_fallback() -> None:
    table: ProjectionTable = {
        "Player C": {
            "Team": "MIA",
            "DK Position": "PF",
            "DK Salary": "6200",
            "Minutes": "31",
            "DK Points": "29.4",
        }
    }

    normalized = normalize_projection_table(table)
    assert normalized["Player C"]["Name"] == "Player C"
    assert normalized["Player C"]["Salary"] == 6200
    assert normalized["Player C"]["Minutes"] == 31.0
    assert normalized["Player C"]["DK Points"] == 29.4


@pytest.mark.parametrize(
    ("record", "missing"),
    [
        ({"DK Own": None}, True),
        ({"DK Own": "n/a"}, True),
        ({}, True),
        ({"DK Own": 0}, False),
        ({"DK Own": "22.5"}, False),
    ],
)
def test_normalize_projection_record_marks_missing_ownership(record: dict, missing: bool) -> None:
    normalized = normalize_projection_record(record, player_name="Player E")

    assert normalized["DK Own Missing"] is missing
    assert normalized["DK Own"] == (22.5 if record.get("DK Own") == "22.5" else 0.0)


def test_normalize_projection_record_marks_a_percent_string_as_missing_ownership() -> None:
    # to_float reads "57.8%" as the fraction 0.578, which is not percentage points; the snapshot must not ship it.
    normalized = normalize_projection_record({"DK Own": "57.8%"}, player_name="Player F")

    assert normalized["DK Own Missing"] is True
