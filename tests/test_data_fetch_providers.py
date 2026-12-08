from datetime import datetime, timezone
from typing import cast

import pytest

from nba_sheet.services import data_fetch
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.providers.models import ProviderFetchResult
from nba_sheet.services.types import ProjectionTable


class _Resp:
    def __init__(self, text: str) -> None:
        self.text = text


class _EtrServiceFake:
    pass


class _FlabsServiceFake:
    def __init__(self) -> None:
        self.session = object()


@pytest.mark.parametrize("preparsed", [False, True])
def test_fetch_etr_data_normalizes_provider_output(monkeypatch, preparsed) -> None:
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

    class _ProviderFake:
        def __init__(self, etr_service, logger):
            self.etr_service = etr_service
            self.logger = logger

        def fetch(self, html_content: str, include_all: bool = True) -> ProviderFetchResult:
            assert not preparsed, "already validated projections should be reused"
            assert html_content == "<html></html>"
            return ProviderFetchResult(
                records=base_table,
                records_all=base_table if include_all else {},
                available=True,
            )

    saved: dict[str, object] = {}
    monkeypatch.setattr(data_fetch, "EtrProvider", _ProviderFake)
    monkeypatch.setattr(data_fetch, "save_etr_player_data", lambda table: saved.setdefault("table", table))

    setup_data = cast(
        SetupData,
        {
            "etr_changed": True,
            "force_update": False,
            "constraints_changed": False,
            "last_updated_on_etr": datetime(2026, 2, 8, 18, 0, tzinfo=timezone.utc),
            "etr_response": _Resp("<html></html>"),
            "etr_service": _EtrServiceFake(),
        },
    )
    setup_data["etr_projections"] = (None, ProviderFetchResult(records=base_table, records_all=base_table))[preparsed]

    data_dict, data_all, available, _updated = data_fetch.fetch_etr_data(setup_data)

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
                # Raw FLabs parser output carries a None salary placeholder, which the record type does not allow.
                records=cast(
                    ProjectionTable,
                    {
                        "Player B": {
                            "Name": "Player B",
                            "Team": "NYK",
                            "DK Position": "SF",
                            "DK Salary": None,
                            "Minutes": "28.5",
                            "DK Points": "30.1",
                        }
                    },
                ),
                available=True,
            )

    monkeypatch.setattr(data_fetch, "FlabsProvider", _ProviderFake)

    created_dt = datetime(2026, 2, 8, 18, 0, tzinfo=timezone.utc)
    setup_data = cast(
        SetupData,
        {
            "flabs_changed": True,
            "force_update": False,
            "metadata": {"csv_date_str": "2_8_2026"},
            "flabs_created_dt": created_dt,
            "flabs_service": _FlabsServiceFake(),
        },
    )

    flabs_dict, returned_dt = data_fetch.fetch_flabs_data(setup_data)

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

    setup_data = cast(
        SetupData,
        {
            "flabs_disabled": True,
            "flabs_changed": False,
            "force_update": False,
            "metadata": {},
            "flabs_created_dt": datetime(2026, 2, 8, 18, 0, tzinfo=timezone.utc),
            "flabs_service": None,
        },
    )

    flabs_dict, returned_dt = data_fetch.fetch_flabs_data(setup_data)

    assert flabs_dict == {}
    assert returned_dt is None


def test_fetch_etr_data_handles_missing_or_failed_response(monkeypatch) -> None:
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path: None)
    setup_data = cast(
        SetupData,
        {
            "etr_changed": False,
            "force_update": False,
            "constraints_changed": False,
            "last_updated_on_etr": datetime(2026, 2, 8, 18, 0, tzinfo=timezone.utc),
            "etr_response": None,
            "etr_service": _EtrServiceFake(),
        },
    )

    data_dict, data_all, available, _updated = data_fetch.fetch_etr_data(setup_data)

    assert available is False
    assert data_dict == {}
    assert data_all == {}


def test_fetch_etr_data_uses_fresh_cache_when_transports_fail(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 18, 0, tzinfo=timezone.utc)
    monkeypatch.setattr(data_fetch, "_cache_age_seconds", lambda _path: 30)
    monkeypatch.setattr(data_fetch, "load_etr_player_data", lambda: {"Player A": {"DK Points": "32"}})
    setup_data = cast(
        SetupData,
        {
            "etr_changed": False,
            "force_update": False,
            "constraints_changed": False,
            "last_updated_on_etr": previous,
            "etr_response": None,
            "etr_service": _EtrServiceFake(),
        },
    )

    main, all_slates, available, updated_at = data_fetch.fetch_etr_data(setup_data)

    assert main["Player A"]["DK Points"] == 32.0
    assert (all_slates, available, updated_at) == ({}, True, previous)
