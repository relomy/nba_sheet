"""A run keeps a copy of the ETR update it fetched, and nothing about the copy can change the run."""

from typing import Any

import pytest

from nba_sheet.pipeline import run_pipeline
from nba_sheet.services.pipeline_types import PipelineSetup
from nba_sheet.services.providers.models import ProviderFetchResult
from tests.pipeline_helpers import DepsFactory
from tests.typed_fixtures import run_config, services, update_check


def _run(factory: DepsFactory, **overrides: Any) -> list[str]:
    rec = factory.rec
    fakes = {
        "save_run_results": lambda results: rec.record("save_results", results),
        "save_projection_copy": lambda results, config: rec.record("copy", results, config),
        "request_upload": lambda: rec.record("request_upload"),
        "write_nfl_projections": lambda *_a: rec.record("nfl"),
    }
    run_pipeline(factory.deps(**{**fakes, **overrides}), force_update=False, last_updated_file="last.json")
    return rec.names()


def _checked(factory: DepsFactory, *, etr_changed: bool, fetched: bool = False, **config: Any) -> dict[str, Any]:
    setup = PipelineSetup(
        config=run_config(notification_settings=factory.settings, **config),
        services=services(sheet=factory.sheet, bot=factory.bot, flabs_service=object()),
    )
    table = ProviderFetchResult(records={}) if fetched else None
    return {
        "setup_services_and_config": lambda _force: setup,
        "check_update_conditions": lambda *_a: (True, update_check(etr_changed=etr_changed, etr_projections=table)),
    }


def test_the_copy_comes_after_the_upload_request_with_the_runs_own_table_and_lineup():
    factory = DepsFactory()

    names = _run(factory)

    assert names[-5:] == ["save_results", "request_upload", "copy", "nfl", "request_upload"]
    calls = {name: args for name, args, _kwargs in factory.rec.calls}
    results, config = calls["copy"]
    assert results is calls["save_results"][0]
    assert results.etr_table is factory.etr_data is calls["optimize"][0]
    assert results.etr_opto is calls["notify"][0]["ETR DK Points"]
    assert (config.required_players, config.ignored_players) == (["Req"], ["Skip"])


@pytest.mark.parametrize("reason", ["force_update", "constraints_changed"])
def test_a_rerun_that_uses_its_own_fetch_offers_a_copy(reason: str):
    factory = DepsFactory()

    assert "copy" in _run(factory, **_checked(factory, etr_changed=False, fetched=True, **{reason: True}))


@pytest.mark.parametrize("reason", ["force_update", "constraints_changed"])
def test_a_rerun_with_nothing_fetched_saves_no_copy(reason: str):
    factory = DepsFactory()

    assert "copy" not in _run(factory, **_checked(factory, etr_changed=False, **{reason: True}))


def test_a_run_for_a_pending_change_that_fetched_its_table_offers_a_copy():
    factory = DepsFactory()

    assert "copy" in _run(factory, **_checked(factory, etr_changed=False, fetched=True, etr_constraints_pending=True))


def test_a_run_on_the_cached_table_saves_no_copy():
    factory = DepsFactory()

    assert "copy" not in _run(factory, **_checked(factory, etr_changed=False))


def test_a_run_without_etr_projections_saves_no_copy():
    assert "copy" not in _run(DepsFactory(), fetch_etr_data=lambda *_a, **_k: ({}, {}, False, None))


def test_a_failing_copy_is_logged_and_the_run_finishes(caplog: pytest.LogCaptureFixture):
    def explode(*_args: Any) -> None:
        raise OSError("disk full")

    names = _run(DepsFactory(), save_projection_copy=explode)

    assert names[-4:] == ["save_results", "request_upload", "nfl", "request_upload"]
    assert "PROJECTION_COPY_SAVE_FAILED" in caplog.text
    assert "disk full" in caplog.text
