from datetime import UTC, datetime
from typing import Any, cast

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.pipeline_types import RunConfig, Services
from nba_sheet.services.providers.models import ProviderUpdate
from tests.clock_lock import FIXED_NOW
from tests.typed_fixtures import run_config, services


class _EtrServiceFake:
    def get(self, _url):
        class _Resp:
            text = "<html></html>"

        return _Resp()


class _FlabsServiceFake:
    session = object()


def _base_setup(constraints_changed: bool, **service_overrides: Any) -> tuple[RunConfig, Services]:
    stamp = datetime(2026, 2, 8, 12, 0, tzinfo=UTC)
    config = run_config(
        required_players=["Req One"],
        ignored_players=["Ignore One"],
        constraints_changed=constraints_changed,
        last_updated_etr=stamp,
        last_updated_flabs=stamp,
    )
    return config, services(**{"etr_service": _EtrServiceFake(), **service_overrides})


def test_check_update_conditions_skips_when_unchanged_constraints(monkeypatch) -> None:
    stamp = datetime(2026, 2, 8, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(
        setup_mod.EtrProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=previous_updated_at is None or stamp > previous_updated_at,
            updated_at=stamp,
            metadata={"response": _EtrServiceFake().get("")},
        ),
    )

    config, svc = _base_setup(constraints_changed=False)
    should_run, _check = setup_mod.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is False


def test_check_update_conditions_runs_when_constraints_changed(monkeypatch) -> None:
    stamp = datetime(2026, 2, 8, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(
        setup_mod.EtrProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=previous_updated_at is None or stamp > previous_updated_at,
            updated_at=stamp,
            metadata={"response": _EtrServiceFake().get("")},
        ),
    )

    config, svc = _base_setup(constraints_changed=True)
    should_run, _check = setup_mod.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is True


def test_check_update_conditions_skips_with_flabs_fallback_timestamp(monkeypatch) -> None:
    monkeypatch.setattr(
        setup_mod.EtrProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=False,
            updated_at=previous_updated_at,
            metadata={"response": _EtrServiceFake().get("")},
        ),
    )
    monkeypatch.setattr(
        setup_mod.FlabsProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=False,
            updated_at=previous_updated_at,
            metadata={
                "path": "/unused",
                "csv_date_str": "2_8_2026",
                "created_date": "2026-02-08T12:30:00Z",
                "created_date_source": "fallback:now_utc",
            },
        ),
    )

    config, svc = _base_setup(constraints_changed=False, flabs_service=cast(Any, _FlabsServiceFake()))
    should_run, _check = setup_mod.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is False


def test_resolve_player_constraint_conflicts_ignored_wins() -> None:
    required, ignored, conflicts = setup_mod.resolve_player_constraint_conflicts(
        required_players=["A", "B", "C"],
        ignored_players=["B", "X", "C"],
    )
    assert required == ["A"]
    assert ignored == ["B", "X", "C"]
    assert conflicts == ["B", "C"]


def test_resolve_player_constraint_conflicts_lists_a_repeated_required_player_once() -> None:
    required, _, conflicts = setup_mod.resolve_player_constraint_conflicts(
        required_players=["A", "B", "A"],
        ignored_players=["A"],
    )
    assert required == ["B"]
    assert conflicts == ["A"]


def test_compute_constraint_state_normalizes_and_tracks_change() -> None:
    state = setup_mod._compute_constraint_state(
        required_players=["A", "B", "C"],
        ignored_players=["B", "X", "C"],
        previous_required_signature="A|B|C",
        previous_ignored_signature="X",
    )

    assert state["required_players"] == ["A"]
    assert state["ignored_players"] == ["B", "X", "C"]
    assert state["constraint_conflicts"] == ["B", "C"]
    assert state["required_players_signature"] == "A"
    assert state["ignored_players_signature"] == "B|C|X"
    assert state["constraints_changed"] is True


def test_check_update_conditions_handles_etr_failure_gracefully_when_no_other_updates(monkeypatch) -> None:
    monkeypatch.setattr(
        setup_mod.EtrProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=False,
            updated_at=previous_updated_at,
            metadata={"response": None},
        ),
    )

    config, svc = _base_setup(constraints_changed=False, flabs_disabled=True)
    should_run, _check = setup_mod.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is False


def test_check_update_conditions_allows_forced_or_constraint_runs_when_etr_fails(monkeypatch) -> None:
    monkeypatch.setattr(
        setup_mod.EtrProvider,
        "check_update",
        lambda _self, previous_updated_at, now: ProviderUpdate(
            changed=False,
            updated_at=previous_updated_at,
            metadata={"response": None},
        ),
    )

    config, svc = _base_setup(constraints_changed=True, flabs_disabled=True)
    should_run, _check = setup_mod.check_update_conditions(config, svc, now=lambda: FIXED_NOW)
    assert should_run is True
