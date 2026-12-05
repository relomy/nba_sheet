from datetime import datetime, timezone
from typing import Any, cast

from nba_sheet.pipeline import _etr_timestamp_to_save
from nba_sheet.pipeline import run_pipeline
from nba_sheet.services.providers.etr_provider import EtrProvider
from tests.etr_helpers import PROJECTION_HTML
from tests.pipeline_helpers import DepsFactory


class _Response:
    def __init__(self, text: str) -> None:
        self.text = text


class _EtrServiceFake:
    is_logged_in = True

    def get(self, _url: str) -> _Response:
        return _Response(PROJECTION_HTML)


def test_etr_timestamp_saved_only_when_etr_rows_loaded() -> None:
    fetched = datetime(2026, 11, 25, 22, 3, tzinfo=timezone.utc)
    previous = datetime(2026, 11, 22, 20, 52, tzinfo=timezone.utc)

    assert _etr_timestamp_to_save(True, fetched, previous) == fetched
    assert _etr_timestamp_to_save(False, fetched, previous) == previous
    assert _etr_timestamp_to_save(False, fetched, None) is None


def test_fallback_timestamp_is_not_saved_and_later_real_update_is_detected(monkeypatch) -> None:
    previous = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
    fallback_wall_clock = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
    real_update = datetime(2026, 11, 25, 9, 58, tzinfo=timezone.utc)

    class _FallbackClock:
        @classmethod
        def now(cls, _tz):
            return fallback_wall_clock

    monkeypatch.setattr("nba_sheet.services.providers.etr_provider.datetime", _FallbackClock)
    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, _html: None,
    )
    provider = EtrProvider(etr_service=cast(Any, _EtrServiceFake()))
    monkeypatch.setattr(provider, "_fetch_html_with_browser", lambda: None)

    fallback = provider.check_update(previous_updated_at=previous)
    saved_timestamp = _etr_timestamp_to_save(True, fallback.updated_at, previous, True)
    assert _etr_timestamp_to_save(True, fallback.updated_at, None, True) is None

    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, _html: real_update,
    )
    real = provider.check_update(previous_updated_at=saved_timestamp)

    assert fallback.updated_at == fallback_wall_clock
    assert saved_timestamp == previous
    assert real.changed is True


def test_pipeline_preserves_previous_timestamp_when_etr_time_is_fallback() -> None:
    previous = datetime(2026, 11, 25, 9, 0, tzinfo=timezone.utc)
    fallback_wall_clock = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
    factory = DepsFactory()
    setup = factory.deps().setup_services_and_config(False)
    setup.update(last_updated_etr=previous, etr_updated_at_is_fallback=True)

    run_pipeline(
        factory.deps(
            setup_services_and_config=lambda _force: setup,
            fetch_etr_data=lambda _setup: (factory.etr_data, factory.etr_all, True, fallback_wall_clock),
        ),
        force_update=False,
        last_updated_file="last.json",
    )

    saved = next(call for call in factory.rec.calls if call[0] == "write_last")
    assert saved[1][1] == previous


def test_pipeline_does_not_save_fallback_timestamp_without_previous_timestamp() -> None:
    fallback_wall_clock = datetime(2026, 11, 25, 10, 0, tzinfo=timezone.utc)
    factory = DepsFactory()
    setup = factory.deps().setup_services_and_config(False)
    setup.update(last_updated_etr=None, etr_updated_at_is_fallback=True)

    run_pipeline(
        factory.deps(
            setup_services_and_config=lambda _force: setup,
            fetch_etr_data=lambda _setup: (factory.etr_data, factory.etr_all, True, fallback_wall_clock),
        ),
        force_update=False,
        last_updated_file="last.json",
    )

    saved = next(call for call in factory.rec.calls if call[0] == "write_last")
    assert saved[1][1] is None
