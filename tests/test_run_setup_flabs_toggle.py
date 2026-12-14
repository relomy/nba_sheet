from datetime import UTC, datetime
from typing import Any

import pytest

from nba_sheet.services import run_setup
from nba_sheet.services.providers.models import ProviderUpdate
from tests.clock_lock import FIXED_NOW
from tests.typed_fixtures import run_config, services

pytestmark = pytest.mark.usefixtures("frozen_now")


class _SheetFake:
    def get_required_players(self) -> list[str]:
        return []

    def get_ignored_players(self) -> list[str]:
        return []


class _EtrServiceFake:
    def __init__(self, username: str, password: str, *, now) -> None:
        self.username = username
        self.password = password
        self.logged_in = False

    def login(self) -> None:
        self.logged_in = True


def test_setup_services_skips_flabs_service_when_disabled(monkeypatch):
    monkeypatch.setattr(
        run_setup,
        "load_config",
        lambda: {
            "etr_username": "etr_u",
            "etr_password": "etr_p",
            "spreadsheet_id": "sheet",
            "discord_webhook": "hook",
            "send_notifications": True,
            "notify_lineups": {},
            "fetch_flabs_data": False,
        },
    )
    monkeypatch.setattr(run_setup, "build_dfs_sheet_service", lambda spreadsheet_id, now: _SheetFake())
    monkeypatch.setattr(run_setup, "read_last_updated", lambda _path: {})
    monkeypatch.setattr(run_setup, "WebhookSender", lambda webhook, chunk_messages=True: object())
    monkeypatch.setattr(run_setup, "EtrService", _EtrServiceFake)

    flabs_ctor_calls: list[tuple[Any, ...]] = []

    def record_flabs_ctor(*args, **kwargs):
        flabs_ctor_calls.append((args, kwargs))
        raise AssertionError("FlabsService should not be constructed")

    monkeypatch.setattr(run_setup, "FlabsService", record_flabs_ctor)

    setup_data = run_setup.setup_services_and_config(force_update=False)

    assert flabs_ctor_calls == []
    assert setup_data.services.flabs_service is None
    assert setup_data.services.flabs_disabled is True


def test_check_update_conditions_skips_flabs_provider_when_disabled(monkeypatch):
    stamp = datetime(2026, 2, 8, 12, 0, tzinfo=UTC)

    def fail_if_flabs_provider_used(*_args, **_kwargs):
        raise AssertionError("FLabs provider should not be used when disabled")

    monkeypatch.setattr(run_setup, "FlabsProvider", fail_if_flabs_provider_used)
    monkeypatch.setattr(
        run_setup.EtrProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=True,
            updated_at=stamp,
            metadata={"response": object()},
        ),
    )

    config = run_config(constraints_changed=True, last_updated_etr=None, last_updated_flabs=stamp)
    svc = services(flabs_disabled=True, etr_service=object())

    should_run, check = run_setup.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is True
    assert check.flabs_created_dt is None
    assert check.flabs_changed is False


def test_failed_etr_fetch_keeps_previous_timestamp_without_fallback(monkeypatch):
    stamp = datetime(2026, 2, 8, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(run_setup.EtrProvider, "_fetch_usable_projections", lambda _self: None)
    config = run_config(force_update=True, last_updated_etr=stamp, last_updated_flabs=None)
    svc = services(flabs_disabled=True, etr_service=object())

    should_run, check = run_setup.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is True
    assert check.last_updated_on_etr == stamp
    assert check.etr_updated_at_is_fallback is False
