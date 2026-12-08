from datetime import datetime, timezone
from typing import cast

import nba_sheet.services.projections_pipeline as projections_module
from nba_sheet.services.data_fetch import enrich_with_schedule
from nba_sheet.services.projections_pipeline import process_flabs_projections
from nba_sheet.services.types import ProjectionTable


def test_enrich_with_schedule_sets_tipoff_fields():
    data: ProjectionTable = {
        "Player A": {
            "Team": "LAL",
            "DK Position": "SF",
            "DK Salary": "7000",
            "Minutes": 30,
            "DK Points": 40,
        }
    }
    tip = datetime(2026, 1, 2, 1, 30, tzinfo=timezone.utc)
    tipoffs = {"LAL": tip}
    matchups = {"LAL": "LAL@BOS"}

    enrich_with_schedule(data, {}, tipoffs, matchups)

    rec = data["Player A"]
    assert rec["Game"] == "LAL@BOS"
    assert rec["Tipoff (ET)"] == "2026-01-01 20:30"
    assert rec["TipoffUtc"] == "2026-01-02T01:30:00Z"
    assert rec["TipoffSortKey"] == str(int(tip.timestamp()))


def test_enrich_with_schedule_handles_non_string_team():
    # A non-string Team is deliberately off-type: the record type forbids it, the enrichment must tolerate it.
    data = cast(
        ProjectionTable,
        {
            "Player A": {
                "Team": 123,
                "DK Position": "SF",
                "DK Salary": "7000",
                "Minutes": 30,
                "DK Points": 40,
            }
        },
    )
    enrich_with_schedule(data, {}, {}, {})
    rec = data["Player A"]
    assert rec["Game"] == ""
    assert rec["Tipoff (ET)"] == ""
    assert rec["TipoffUtc"] == ""
    assert rec["TipoffSortKey"] == ""


def test_process_flabs_projections_enriches_tipoff(tmp_path, monkeypatch):
    # Prepare alias/unmatched paths used by process_flabs_projections
    alias_path = tmp_path / "aliases.json"
    unmatched_path = tmp_path / "unmatched.json"
    alias_path.write_text("{}", encoding="utf-8")
    unmatched_path.write_text("[]", encoding="utf-8")

    monkeypatch.setattr(projections_module, "ALIAS_FILE", str(alias_path))
    monkeypatch.setattr(projections_module, "UNMATCHED_FILE", str(unmatched_path))

    flabs: ProjectionTable = {
        "LeBron James": {
            "Team": "LAL",
            "DK Position": "SF",
            "Minutes": 30,
            "DK Points": 40,
        }
    }
    etr: ProjectionTable = {
        "LeBron James": {
            "Team": "LAL",
            "DK Position": "SF",
            "DK Salary": "10000",
            "Minutes": 32,
            "DK Points": 42,
        }
    }
    tip = datetime(2026, 1, 2, 1, 0, tzinfo=timezone.utc)
    tipoffs = {"LAL": tip}
    matchups = {"LAL": "LAL@BOS"}

    result, _ = process_flabs_projections(
        flabs_dict=flabs,
        data_dict=etr,
        etr_all_dict=etr,
        etr_data_available=True,
        team_tipoffs=tipoffs,
        team_matchups=matchups,
    )

    rec = result["LeBron James"]
    assert rec["Game"] == "LAL@BOS"
    assert rec["Tipoff (ET)"] == "2026-01-01 20:00"
    assert rec["TipoffUtc"] == "2026-01-02T01:00:00Z"
    assert rec["TipoffSortKey"] == str(int(tip.timestamp()))
