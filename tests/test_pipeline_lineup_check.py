"""The pipeline runs the Lineup check on runs with and without something new (docs/lineup-check.md)."""

import logging
from dataclasses import replace
from datetime import UTC

import pytest

from nba_sheet import config as app_config
from nba_sheet.cli import main as cli_main
from nba_sheet.pipeline import run_pipeline
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.etr_outcome import LastEtrCheck
from nba_sheet.services.lineup_handler import normalize_metric_state
from nba_sheet.services.metrics import ETR
from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.slate_window import production_day_tipoffs
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import EtrRun
from tests.lineup_check_helpers import LINEUP, TIPOFFS, at
from tests.lineup_notification_helpers import FixedClock, InMemoryNotificationStateStore, RecordingSender
from tests.pipeline_helpers import DepsFactory
from tests.typed_fixtures import update_check

SETTINGS = NotificationSettings(notify_lineups={ETR.key: True}, discord_components_v2=False)


def _saved_state() -> InMemoryNotificationStateStore:
    lineup = {"Lineup": [{"Name": name, "Position": "PG"} for name in LINEUP], f"Total {ETR.key}": 254.3}
    check = {
        "recorded_at": at(16, 10).astimezone(UTC).isoformat(),
        "players_changed_at": at(16, 10).isoformat(),
        "teams": ["AAA", "BBB"],
        "projections_at": at(18, 42).isoformat(),
        "unsent_projections": None,
        "sent_slate": None,
    }
    state = normalize_metric_state({"current_lineup": lineup, "lineup_check": check})
    return InMemoryNotificationStateStore({ETR.key: state})


def _run_with_nothing_new(factory: DepsFactory, **overrides) -> None:
    def check(*_args):
        return False, update_check(etr_check=LastEtrCheck(missed=True, succeeded_at=at(18, 34)))

    deps = factory.deps(
        check_update_conditions=check,
        notification_state_store=_saved_state(),
        clock=FixedClock(at(18, 50)),
        day_tipoffs=lambda _now: TIPOFFS,
        **overrides,
    )
    run_pipeline(deps, force_update=False, last_updated_file="x.json")


def _factory() -> DepsFactory:
    factory = DepsFactory()
    factory.settings = SETTINGS
    factory.bot = RecordingSender()
    return factory


def test_a_run_with_nothing_new_sends_the_check_with_the_runs_etr_check():
    factory = _factory()

    _run_with_nothing_new(factory)

    (message,) = factory.bot.messages
    assert message.startswith("**✅ Lineup check: no changes since 4:10 PM**")
    assert message.endswith("since 6:34 PM*")
    assert "notify" not in factory.rec.names()


def test_a_failing_check_is_logged_and_the_nfl_step_still_runs(caplog):
    factory = _factory()
    nfl_runs: list[object] = []

    def broken(_now):
        raise RuntimeError("boom")

    with caplog.at_level(logging.ERROR):
        deps_overrides = {"write_nfl_projections": lambda *args: nfl_runs.append(args)}
        deps = factory.deps(
            allow_updates=False,
            notification_state_store=_saved_state(),
            clock=FixedClock(at(18, 50)),
            day_tipoffs=broken,
            **deps_overrides,
        )
        run_pipeline(deps, force_update=False, last_updated_file="x.json")

    assert "LINEUP_CHECK_FAILED" in caplog.text
    assert len(nfl_runs) == 1


def test_a_failing_check_of_the_saved_lineup_does_not_end_a_run_with_no_etr_data(caplog):
    factory = _factory()

    def broken(_now):
        raise RuntimeError("boom")

    deps = factory.deps(
        fetch_etr_data=lambda *_args, **_kwargs: ({}, {}, False, None),
        notification_state_store=_saved_state(),
        clock=FixedClock(at(18, 50)),
        day_tipoffs=broken,
    )
    with caplog.at_level(logging.ERROR):
        run_pipeline(deps, force_update=False, last_updated_file="x.json")

    assert "LINEUP_CHECK_FAILED" in caplog.text
    assert "write_last" in factory.rec.names()


def _with_a_pending_change(factory: DepsFactory):
    """The setup of a run whose locked or ignored players have no ETR lineup yet."""
    setup = factory.deps().setup_services_and_config

    def pending(force_update):
        data = setup(force_update)
        cooldown = EtrCooldown(app_config.etr_cooldown_path(), lambda: at(18, 50))  # no alert sent
        return replace(
            data,
            config=replace(data.config, etr_constraints_pending=True),
            services=replace(data.services, etr_cooldown=cooldown),
        )

    return pending


def test_a_run_with_nothing_new_does_not_vouch_for_a_lineup_with_a_change_pending():
    factory = _factory()

    _run_with_nothing_new(factory, setup_services_and_config=_with_a_pending_change(factory))

    assert factory.bot.messages == []


def test_a_run_with_no_etr_data_does_not_vouch_for_a_lineup_with_a_change_pending():
    factory = _factory()
    deps = factory.deps(
        setup_services_and_config=_with_a_pending_change(factory),
        check_update_conditions=lambda *_args: (True, update_check(etr_check=LastEtrCheck(False, at(18, 34)))),
        fetch_etr_data=lambda *_args, **_kwargs: ({}, {}, False, None),
        notification_state_store=_saved_state(),
        clock=FixedClock(at(18, 50)),
        day_tipoffs=lambda _now: TIPOFFS,
    )

    run_pipeline(deps, force_update=False, last_updated_file="x.json")

    assert factory.bot.messages == []


def test_a_pending_change_still_gets_the_out_of_date_warning():
    factory = _factory()

    def check(*_args):
        return False, update_check(etr_check=LastEtrCheck(missed=True, succeeded_at=at(17, 5)))

    deps = factory.deps(
        setup_services_and_config=_with_a_pending_change(factory),
        check_update_conditions=check,
        notification_state_store=_saved_state(),
        clock=FixedClock(at(18, 50)),
        day_tipoffs=lambda _now: TIPOFFS,
    )

    run_pipeline(deps, force_update=False, last_updated_file="x.json")

    (message,) = factory.bot.messages
    assert message.startswith("**⚠️ Lineup check: projections may be out of date**")


def test_a_run_with_new_data_hands_the_check_to_the_notifications_run():
    factory = _factory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="x.json")

    (kwargs,) = [kwargs for name, _args, kwargs in factory.rec.calls if name == "notify"]
    assert kwargs["lineup_check"].settings == SETTINGS
    assert kwargs["lineup_check"].projections_at == update_check().last_updated_on_etr


@pytest.mark.usefixtures("frozen_now")
def test_the_update_check_carries_the_latest_etr_check(tmp_path):
    run = EtrRun(tmp_path)
    run.etr.login_ok = True

    check = run.invoke()

    assert check.etr_check is not None
    assert (check.etr_check.missed, check.etr_check.succeeded_at) == (False, FIXED_NOW)


def test_the_entry_point_gives_the_check_the_real_schedule(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(app_config, "optimized_lineups_path", lambda: tmp_path / "optimized_lineups.json")
    monkeypatch.setattr(cli_main, "run_pipeline", lambda deps, **_kwargs: seen.update(deps=deps))

    cli_main.main()

    assert seen["deps"].day_tipoffs is production_day_tipoffs
