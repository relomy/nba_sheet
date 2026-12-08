import json
import logging
import os

from nba_sheet.services.player_name_resolver import resolve_flabs_names
from nba_sheet.services.types import ProjectionTable


def test_alias_map_resolution(tmp_path) -> None:
    logger = logging.getLogger("player_name_resolver_test")
    alias_path = tmp_path / "aliases.json"
    unmatched_path = tmp_path / "unmatched.json"
    with open(alias_path, "w", encoding="utf-8") as file:
        json.dump({"Nic Claxton": "Nicolas Claxton"}, file)

    etr: ProjectionTable = {
        "Nicolas Claxton": {
            "Team": "BKN",
            "DK Position": "C",
            "DK Points": "30.0",
        }
    }
    flabs: ProjectionTable = {
        "Nic Claxton": {
            "Team": "BKN",
            "DK Position": "C",
            "DK Points": 28.0,
        }
    }

    resolved = resolve_flabs_names(flabs, etr, str(alias_path), str(unmatched_path), logger=logger)
    assert "Nicolas Claxton" in resolved
    assert resolved["Nicolas Claxton"]["Alias"] == "Nic Claxton"
    assert resolved["Nicolas Claxton"]["Name"] == "Nicolas Claxton"
    assert not os.path.exists(unmatched_path)


def test_normalized_name_resolution(tmp_path) -> None:
    logger = logging.getLogger("player_name_resolver_test")
    alias_path = tmp_path / "aliases.json"
    unmatched_path = tmp_path / "unmatched.json"
    with open(alias_path, "w", encoding="utf-8") as file:
        json.dump({}, file)

    etr: ProjectionTable = {
        "Jalen Brunson": {
            "Team": "NYK",
            "DK Position": "PG",
            "DK Points": "40.0",
        }
    }
    flabs: ProjectionTable = {
        "Jalen Brunson Jr.": {
            "Team": "NYK",
            "DK Position": "PG",
            "DK Points": 39.0,
        }
    }

    resolved = resolve_flabs_names(flabs, etr, str(alias_path), str(unmatched_path), logger=logger)
    assert "Jalen Brunson" in resolved
    assert resolved["Jalen Brunson"]["Alias"] == "Jalen Brunson Jr."
    assert resolved["Jalen Brunson"]["Name"] == "Jalen Brunson"
    assert not os.path.exists(unmatched_path)


def test_fuzzy_match_with_position_compatibility(tmp_path) -> None:
    logger = logging.getLogger("player_name_resolver_test")
    alias_path = tmp_path / "aliases.json"
    unmatched_path = tmp_path / "unmatched.json"
    with open(alias_path, "w", encoding="utf-8") as file:
        json.dump({}, file)

    etr: ProjectionTable = {
        "Klay Thompson": {
            "Team": "GSW",
            "DK Position": "SG",
            "DK Points": "28.0",
        }
    }
    flabs: ProjectionTable = {
        "Klay Thompsn": {
            "Team": "GSW",
            "DK Position": "SG",
            "DK Points": 27.0,
        }
    }

    resolved = resolve_flabs_names(flabs, etr, str(alias_path), str(unmatched_path), logger=logger)
    assert "Klay Thompson" in resolved
    assert resolved["Klay Thompson"]["Alias"] == "Klay Thompsn"
    assert resolved["Klay Thompson"]["Name"] == "Klay Thompson"
    assert not os.path.exists(unmatched_path)


def test_fuzzy_rejected_when_positions_incompatible(tmp_path) -> None:
    logger = logging.getLogger("player_name_resolver_test")
    alias_path = tmp_path / "aliases.json"
    unmatched_path = tmp_path / "unmatched.json"
    with open(alias_path, "w", encoding="utf-8") as file:
        json.dump({}, file)

    etr: ProjectionTable = {
        "Klay Thompson": {
            "Team": "GSW",
            "DK Position": "SG",
            "DK Points": "28.0",
        }
    }
    flabs: ProjectionTable = {
        "Klay Thompsn": {
            "Team": "GSW",
            "DK Position": "C",
            "DK Points": 27.0,
        }
    }

    resolved = resolve_flabs_names(flabs, etr, str(alias_path), str(unmatched_path), logger=logger)
    assert "Klay Thompsn" in resolved
    assert os.path.exists(unmatched_path)


def test_duplicate_resolution_keeps_higher_points(tmp_path) -> None:
    logger = logging.getLogger("player_name_resolver_test")
    alias_path = tmp_path / "aliases.json"
    unmatched_path = tmp_path / "unmatched.json"
    with open(alias_path, "w", encoding="utf-8") as file:
        json.dump({}, file)

    etr: ProjectionTable = {
        "Klay Thompson": {
            "Team": "GSW",
            "DK Position": "SG",
            "DK Points": "28.0",
        }
    }
    flabs: ProjectionTable = {
        "Klay Thompson": {
            "Team": "GSW",
            "DK Position": "SG",
            "DK Points": 25.0,
        },
        "Klay Thompsn": {
            "Team": "GSW",
            "DK Position": "SG",
            "DK Points": 29.0,
        },
    }

    resolved = resolve_flabs_names(flabs, etr, str(alias_path), str(unmatched_path), logger=logger)
    assert "Klay Thompson" in resolved
    assert resolved["Klay Thompson"]["DK Points"] == 29.0
