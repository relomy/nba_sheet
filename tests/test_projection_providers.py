from datetime import UTC, datetime
from typing import Any, cast

from nba_sheet.services.etr_outcome import Delivered
from nba_sheet.services.providers.etr_provider import EtrProvider
from nba_sheet.services.providers.flabs_provider import FlabsProvider
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML


class _Response:
    def __init__(self, text: str = "") -> None:
        self.text = text


class _EtrServiceFake:
    is_logged_in: bool = True

    def __init__(self, text: str = PROJECTION_HTML) -> None:
        self._resp = _Response(text=text)

    def get(self, _url: str) -> _Response:
        return self._resp


class _SessionFake:
    pass


def test_etr_provider_check_update_exposes_response_metadata(monkeypatch) -> None:
    current = datetime(2026, 2, 8, 17, 30, tzinfo=UTC)
    previous = datetime(2026, 2, 8, 17, 0, tzinfo=UTC)

    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, _html: current,
    )

    provider = EtrProvider(etr_service=cast(Any, _EtrServiceFake()))

    def unexpected_browser(_attempt):
        raise AssertionError("usable requests projections should skip Chromium")

    monkeypatch.setattr(provider, "_fetch_html_with_browser", unexpected_browser)
    update = provider.check_update(previous_updated_at=previous, now=FIXED_NOW)

    assert update.changed is True
    assert update.updated_at == current
    assert isinstance(update.outcome, Delivered) and update.outcome.via == "requests"
    assert list(update.outcome.projections.records) == ["Player A"]


def test_etr_provider_marks_present_timestamp_as_real(monkeypatch) -> None:
    current = datetime(2026, 2, 8, 17, 30, tzinfo=UTC)
    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, _html: current,
    )
    provider = EtrProvider(etr_service=cast(Any, _EtrServiceFake()))
    monkeypatch.setattr(provider, "_fetch_html_with_browser", lambda _attempt: None)

    update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert update.updated_at == current
    assert update.updated_at_is_fallback is False


def test_etr_provider_marks_missing_timestamp_as_fallback(monkeypatch) -> None:
    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_projections_last_updated",
        lambda _self, _html: None,
    )
    provider = EtrProvider(etr_service=cast(Any, _EtrServiceFake()))
    monkeypatch.setattr(provider, "_fetch_html_with_browser", lambda _attempt: None)

    update = provider.check_update(previous_updated_at=None, now=FIXED_NOW)

    assert update.updated_at is not None
    assert update.updated_at_is_fallback is True


def test_etr_provider_fetch_returns_main_and_all_tables(monkeypatch) -> None:
    rows_all = [["Name", "DK Points"], ["Player A", "30.0"], ["Player B", "29.0"]]
    rows_main = [["Name", "DK Points"], ["Player A", "30.0"]]

    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.parse_etr_tables",
        lambda _self, _html: (rows_main, rows_all),
    )
    monkeypatch.setattr(
        "nba_sheet.services.providers.etr_provider.EtrParser.list_to_dict",
        staticmethod(lambda rows: {row[0]: {"Name": row[0], "DK Points": row[1]} for row in rows[1:]}),
    )

    provider = EtrProvider(etr_service=cast(Any, _EtrServiceFake()))
    fetched = provider.fetch(html_content="<html></html>", include_all=True)

    assert fetched.available is True
    assert set(fetched.records.keys()) == {"Player A"}
    assert set(fetched.records_all.keys()) == {"Player A", "Player B"}


def test_flabs_provider_check_update_uses_metadata_timestamp(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 17, 0, tzinfo=UTC)
    current = "2026-02-08T17:30:00Z"

    monkeypatch.setattr(
        "nba_sheet.services.providers.flabs_provider.FlabsProjectionMetadataService.fetch",
        lambda _self, _now: {"created_date": current, "csv_date_str": "2_8_2026", "path": "unused"},
    )

    provider = FlabsProvider(session=cast(Any, _SessionFake()))
    update = provider.check_update(previous_updated_at=previous, now=FIXED_NOW)

    assert update.changed is True
    assert update.updated_at == datetime(2026, 2, 8, 17, 30, tzinfo=UTC)
    assert update.metadata["csv_date_str"] == "2_8_2026"


def test_flabs_provider_check_update_treats_fallback_timestamp_as_unchanged(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 17, 0, tzinfo=UTC)
    fallback_now = "2026-02-08T18:30:00Z"

    monkeypatch.setattr(
        "nba_sheet.services.providers.flabs_provider.FlabsProjectionMetadataService.fetch",
        lambda _self, _now: {
            "created_date": fallback_now,
            "created_date_source": "fallback:now_utc",
            "csv_date_str": "2_8_2026",
            "path": "unused",
        },
    )

    provider = FlabsProvider(session=cast(Any, _SessionFake()))
    update = provider.check_update(previous_updated_at=previous, now=FIXED_NOW)

    assert update.changed is False
    assert update.updated_at == previous


def test_flabs_provider_fetch_parses_csv_bytes(monkeypatch) -> None:
    monkeypatch.setattr(
        "nba_sheet.services.providers.flabs_provider.FlabsCSVDownloader.download",
        lambda _self, _metadata, save_to=None: (
            b"PlayerName,Team,Opp,Position,Minutes,FantasyPointsDraftKings\nA,AAA,BBB,PG,30,25.5\n"
        ),
    )
    monkeypatch.setattr(
        "nba_sheet.services.providers.flabs_provider.FlabsParser.read_csv_bytes",
        staticmethod(lambda _bytes: [{"PlayerName": "A"}]),
    )
    monkeypatch.setattr(
        "nba_sheet.services.providers.flabs_provider.FlabsParser.parse",
        lambda _self, _rows: {"A": {"Name": "A", "Team": "AAA", "DK Points": 25.5}},
    )

    provider = FlabsProvider(session=cast(Any, _SessionFake()))
    fetched = provider.fetch(metadata={"csv_date_str": "2_8_2026"})

    assert fetched.available is True
    assert set(fetched.records.keys()) == {"A"}


def test_etr_provider_check_update_skips_when_not_logged_in(monkeypatch) -> None:
    previous = datetime(2026, 2, 8, 17, 0, tzinfo=UTC)
    service = _EtrServiceFake()
    service.is_logged_in = False

    provider = EtrProvider(etr_service=cast(Any, service))
    monkeypatch.setattr(provider, "_fetch_html_with_browser", lambda _attempt: None)
    update = provider.check_update(previous_updated_at=previous, now=FIXED_NOW)

    assert update.changed is False
    assert update.updated_at == previous
    assert not isinstance(update.outcome, Delivered)


def test_etr_provider_check_update_handles_error_response_without_proceeding(monkeypatch) -> None:
    class _ErrorResponse:
        status_code = 403
        text = "<html>Forbidden</html>"

        def __bool__(self) -> bool:
            return False

    class _ErrorEtrServiceFake:
        is_logged_in = True

        def get(self, _url: str) -> _ErrorResponse:
            return _ErrorResponse()

    previous = datetime(2026, 2, 8, 17, 0, tzinfo=UTC)
    provider = EtrProvider(etr_service=cast(Any, _ErrorEtrServiceFake()))
    monkeypatch.setattr(provider, "_fetch_html_with_browser", lambda _attempt: None)
    update = provider.check_update(previous_updated_at=previous, now=FIXED_NOW)

    assert update.changed is False
    assert update.updated_at == previous
