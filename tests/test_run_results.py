"""Saved run results round-trip exactly and load defensively (made-up players only)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from nba_sheet.services.run_results import RunResults, RunResultsError, load_run_results, save_run_results

NY = timezone(timedelta(hours=-5))


def results() -> RunResults:
    return RunResults(
        etr_table={
            "Élie Centré": {"Name": "Élie Centré", "DK Own": 0.0, "DK Salary": "6000", "Minutes": 0.0},
            "Ava Point": {"Name": "Ava Point", "DK Own": None, "DK Own Missing": True},
        },
        etr_opto={"Lineup": [{"Name": "Ava Point", "Position": "PG"}], "Total Salary": 9000},
        topn_analysis={
            "requested_count": 3,
            "found_count": 1,
            "min_lineup_diff": 2,
            "must_have_min_appearances": 2,
            "core_locks": ["Élie Centré"],
            "must_haves": [],
            "strong_pool": ["Ava Point"],
            "exposures": [
                {
                    "name": "Ava Point",
                    "team": "ATL",
                    "position": "PG",
                    "appearances": 1,
                    "exposure_pct": 100.0,
                    "avg_points": 45.0,
                }
            ],
            "ranked_lineups": [{"Lineup": []}],
            "warning": None,
        },
        etr_updated_at=datetime(2026, 12, 4, 19, 5, tzinfo=UTC),
        etr_updated_at_is_fallback=False,
        team_tipoffs={"ATL": datetime(2026, 12, 4, 18, 0, tzinfo=NY)},
        captured_at=datetime(2026, 12, 4, 19, 7, 30, tzinfo=UTC),
    )


def test_round_trip_is_exact(tmp_path: Path) -> None:
    path = tmp_path / "run_results.json"

    save_run_results(path, results())
    loaded = load_run_results(path)

    assert loaded == results()
    assert loaded.team_tipoffs["ATL"].utcoffset() == timedelta(hours=-5)
    assert loaded.etr_table["Élie Centré"]["DK Own"] == 0.0
    assert loaded.etr_table["Ava Point"]["DK Own"] is None
    assert "Élie Centré" in path.read_text(encoding="utf-8")


def test_no_temp_file_is_left_behind(tmp_path: Path) -> None:
    save_run_results(tmp_path / "run_results.json", results())

    assert [p.name for p in tmp_path.iterdir()] == ["run_results.json"]


def test_missing_file_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(RunResultsError, match="missing"):
        load_run_results(tmp_path / "absent.json")


@pytest.mark.parametrize("text", ["", "{not json", "[]", '{"version": 99}', '{"version": 1}'])
def test_unreadable_file_is_an_error(tmp_path: Path, text: str) -> None:
    path = tmp_path / "run_results.json"
    path.write_text(text)

    with pytest.raises(RunResultsError):
        load_run_results(path)


def test_older_file_without_later_fields_loads_with_unknowns(tmp_path: Path) -> None:
    path = tmp_path / "run_results.json"
    save_run_results(path, results())
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("topn_analysis", "etr_updated_at", "etr_opto", "etr_updated_at_is_fallback"):
        del data[key]
    path.write_text(json.dumps(data))

    loaded = load_run_results(path)

    assert loaded.topn_analysis is None
    assert loaded.etr_updated_at is None
    assert loaded.etr_opto is None
    assert loaded.etr_updated_at_is_fallback is True
    assert loaded.etr_table == results().etr_table
