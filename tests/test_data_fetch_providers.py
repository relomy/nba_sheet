import os
from datetime import UTC, datetime
from typing import Any, cast

import pytest

from nba_sheet.services import data_fetch, player_deltas_service, projections_pipeline
from nba_sheet.services.providers.models import ProviderFetchResult
from nba_sheet.services.types import ProjectionTable
from tests.clock_lock import FIXED_NOW
from tests.typed_fixtures import update_check


class _EtrServiceFake:
    pass


class _FlabsServiceFake:
    def __init__(self) -> None:
        self.session = object()


def test_fetch_etr_data_normalizes_provider_output(monkeypatch) -> None:
    base_table: ProjectionTable = {
        "Player A": {
            "Name": "Player A",
            "Team": "LAL",
            "DK Position": "PG",
            "DK Salary": "8,500",
            "Minutes": "31",
            "DK Points": "44.2",
        }
    }

    saved: dict[str, object] = {}
    monkeypatch.setattr(data_fetch, "save_etr_player_data", lambda table: saved.setdefault("table", table))

    check = update_check(
        etr_changed=True,
        last_updated_on_etr=datetime(2026, 2, 8, 18, 0, tzinfo=UTC),
        etr_projections=ProviderFetchResult(records=base_table, records_all=base_table),
    )

    data_dict, data_all, available, _updated = data_fetch.fetch_etr_data(
        check,
        cast(Any, _EtrServiceFake()),
        force_update=False,
        constraints_changed=False,
        now=FIXED_NOW,
    )

    assert available is True
    assert data_dict["Player A"]["Salary"] == 8500
    assert data_dict["Player A"]["Minutes"] == 31.0
    assert data_dict["Player A"]["DK Points"] == 44.2
    assert data_all["Player A"]["Salary"] == 8500
    assert cast(dict, saved["table"])["Player A"]["Salary"] == 8500


def test_fetch_flabs_data_normalizes_provider_output(monkeypatch) -> None:
    class _ProviderFake:
        def __init__(self, session, logger):
            self.session = session
            self.logger = logger

        def fetch(self, metadata, save_to=None, csv_bytes=None) -> ProviderFetchResult:
            _ = metadata, save_to, csv_bytes
            return ProviderFetchResult(
                records={
                    "Player B": {
                        "Name": "Player B",
                        "Team": "NYK",
                        "DK Position": "SF",
                        "DK Salary": None,
                        "Minutes": "28.5",
                        "DK Points": "30.1",
                    }
                },
                available=True,
            )

    monkeypatch.setattr(data_fetch, "FlabsProvider", _ProviderFake)

    created_dt = datetime(2026, 2, 8, 18, 0, tzinfo=UTC)
    check = update_check(flabs_changed=True, metadata={"csv_date_str": "2_8_2026"}, flabs_created_dt=created_dt)

    flabs_dict, returned_dt = data_fetch.fetch_flabs_data(
        check, cast(Any, _FlabsServiceFake()), flabs_disabled=False, force_update=False
    )

    assert returned_dt == created_dt
    assert flabs_dict["Player B"]["DK Salary"] == "0"
    assert flabs_dict["Player B"]["Salary"] == 0
    assert flabs_dict["Player B"]["Minutes"] == 28.5
    assert flabs_dict["Player B"]["DK Points"] == 30.1


def test_fetch_flabs_data_returns_empty_and_none_timestamp_when_disabled(monkeypatch) -> None:
    def fail_if_provider_used(*_args, **_kwargs):
        raise AssertionError("FlabsProvider should not be constructed when disabled")

    monkeypatch.setattr(data_fetch, "FlabsProvider", fail_if_provider_used)

    def fail_exists(_path: str) -> bool:
        raise AssertionError("cache should not be checked when FLabs is disabled")

    monkeypatch.setattr(data_fetch.os.path, "exists", fail_exists)

    check = update_check(flabs_created_dt=datetime(2026, 2, 8, 18, 0, tzinfo=UTC))

    flabs_dict, returned_dt = data_fetch.fetch_flabs_data(check, None, flabs_disabled=True, force_update=False)

    assert flabs_dict == {}
    assert returned_dt is None


def test_fetch_etr_data_handles_missing_or_failed_response(monkeypatch) -> None:
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path, _now: None)
    check = update_check(last_updated_on_etr=datetime(2026, 2, 8, 18, 0, tzinfo=UTC))

    data_dict, data_all, available, _updated = data_fetch.fetch_etr_data(
        check,
        cast(Any, _EtrServiceFake()),
        force_update=False,
        constraints_changed=False,
        now=FIXED_NOW,
    )

    assert available is False
    assert data_dict == {}
    assert data_all == {}


def test_fetch_etr_data_uses_fresh_cache_when_transports_fail(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 18, 0, tzinfo=UTC)
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path, _now: 30)
    monkeypatch.setattr(
        data_fetch, "load_etr_player_data", lambda: {"Player A": {"DK Points": "32", "DK Own Missing": True}}
    )
    check = update_check(last_updated_on_etr=previous)

    main, all_slates, available, updated_at = data_fetch.fetch_etr_data(
        check,
        cast(Any, _EtrServiceFake()),
        force_update=False,
        constraints_changed=False,
        now=FIXED_NOW,
    )

    assert main["Player A"]["DK Points"] == 32.0
    assert (all_slates, available, updated_at) == (main, True, previous)  # the cache stands in for the full table


_OLD_SHAPE_CACHE = {"Player A": {"DK Points": "32", "DK Own": 0.0}}


def test_fetch_etr_data_reparses_instead_of_using_a_cache_written_before_ownership_was_marked(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 18, 0, tzinfo=UTC)
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path, _now: 30)
    # An old cache holds 0.0 for a player ETR gave no ownership for, with nothing to say it was missing.
    monkeypatch.setattr(data_fetch, "load_etr_player_data", lambda: _OLD_SHAPE_CACHE)
    saved: dict[str, ProjectionTable] = {}
    monkeypatch.setattr(data_fetch, "save_etr_player_data", lambda table: saved.setdefault("table", table))
    fresh: ProjectionTable = {"Player A": {"DK Points": "33", "DK Own": "12.5"}}  # type: ignore[typeddict-item]
    check = update_check(
        last_updated_on_etr=previous, etr_projections=ProviderFetchResult(records=fresh, records_all=fresh)
    )

    main, _all_slates, available, _updated_at = data_fetch.fetch_etr_data(
        check, cast(Any, _EtrServiceFake()), force_update=False, constraints_changed=False, now=FIXED_NOW
    )

    assert (main["Player A"]["DK Points"], main["Player A"]["DK Own Missing"], available) == (33.0, False, True)
    assert saved["table"] == main


def test_fetch_etr_data_uses_a_cache_written_before_ownership_was_marked_with_ownership_unknown(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 18, 0, tzinfo=UTC)
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path, _now: 30)
    monkeypatch.setattr(data_fetch, "load_etr_player_data", lambda: _OLD_SHAPE_CACHE)
    check = update_check(last_updated_on_etr=previous)  # ETR was not contacted, so there is nothing to re-parse

    main, _all_slates, available, _updated_at = data_fetch.fetch_etr_data(
        check, cast(Any, _EtrServiceFake()), force_update=False, constraints_changed=False, now=FIXED_NOW
    )

    assert (main["Player A"]["DK Points"], main["Player A"]["DK Own Missing"], available) == (32.0, True, True)


def test_a_solve_from_the_cache_matches_fantasylabs_names_as_a_fetched_run_does(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path, _now: 30)
    cached = {"Alder Birch": {"Team": "AAA", "DK Position": "PG", "DK Salary": "8000", "DK Points": 40.0}}
    cached["Alder Birch"]["DK Own Missing"] = True
    monkeypatch.setattr(data_fetch, "load_etr_player_data", lambda: cached)
    monkeypatch.setattr(projections_pipeline, "ALIAS_FILE", str(tmp_path / "alias.json"))
    monkeypatch.setattr(projections_pipeline, "UNMATCHED_FILE", str(tmp_path / "unmatched.json"))

    table, all_rows, available, _updated = data_fetch.fetch_etr_data(
        update_check(), cast(Any, _EtrServiceFake()), force_update=False, constraints_changed=True, now=FIXED_NOW
    )
    flabs: ProjectionTable = {"Alder Birch Jr.": {"Team": "AAA", "DK Points": 41.0, "Minutes": 34.0}}
    scored, _full = projections_pipeline.process_flabs_projections(flabs, table, all_rows, available, {}, {})

    assert list(scored) == ["Alder Birch"]


def test_an_interrupted_cache_write_leaves_the_old_table(tmp_path, monkeypatch) -> None:
    path = tmp_path / "etr_player_data.json"
    monkeypatch.setattr(player_deltas_service, "ETR_PLAYER_DATA_FILE", str(path))
    old: ProjectionTable = {"Player A": {"DK Points": 32.0}}
    player_deltas_service.save_etr_player_data(old)

    def interrupted(*_args: object) -> None:
        raise OSError("interrupted")

    monkeypatch.setattr(os, "replace", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        player_deltas_service.save_etr_player_data({"Player B": {"DK Points": 20.0}})

    assert player_deltas_service.load_etr_player_data() == old
    assert list(tmp_path.iterdir()) == [path]
