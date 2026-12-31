"""Overlapping runs: the saved lineup is checked only while no run is between its ETR check and notifications."""

import logging
import subprocess
import sys

import pytest

from nba_sheet import config as app_config
from nba_sheet.cli import main as cli_main
from nba_sheet.pipeline import run_pipeline
from nba_sheet.services.etr_outcome import LastEtrCheck
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.run_lock import RunLock
from tests.lineup_check_helpers import TIPOFFS, Slate, at
from tests.lineup_notification_helpers import FixedClock, InMemoryNotificationStateStore, RecordingSender
from tests.pipeline_helpers import DepsFactory
from tests.test_pipeline_lineup_check import _factory, _saved_state
from tests.typed_fixtures import update_check


@pytest.fixture
def lock_path(tmp_path):
    return tmp_path / "optimized_lineups.run.lock"


def _run(factory: DepsFactory, lock: RunLock, store: InMemoryNotificationStateStore, *, new_data: bool, **overrides):
    """A pipeline run at 6:50 PM against ``store``, holding ``lock``."""
    etr_check = LastEtrCheck(missed=False, succeeded_at=at(18, 49))

    def check(*_args):
        return new_data, update_check(etr_check=etr_check)

    deps = factory.deps(
        notification_state_store=store,
        clock=FixedClock(at(18, 50)),
        day_tipoffs=lambda _now: TIPOFFS,
        run_lock=lock,
        **{"check_update_conditions": check} | overrides,
    )
    run_pipeline(deps, force_update=False, last_updated_file="x.json")


def _checks(factory: DepsFactory) -> list[str]:
    assert isinstance(factory.bot, RecordingSender)
    return [message for message in factory.bot.messages if "Lineup check" in message]


def test_a_run_with_nothing_new_stays_quiet_while_another_run_is_solving(lock_path):
    factory, store = _factory(), _saved_state()
    before = store.load()

    def solve_while_the_next_run_starts(*_args):
        _run(factory, RunLock(lock_path), store, new_data=False)
        assert _checks(factory) == []
        assert store.load() == before
        return {}, None

    _run(factory, RunLock(lock_path), store, new_data=True, optimize_lineups=solve_while_the_next_run_starts)
    _run(factory, RunLock(lock_path), store, new_data=False)

    assert "notify" in factory.rec.names()
    assert len(_checks(factory)) == 1


def _solved_nothing(*, etr_data: bool) -> dict:
    """A run whose solve gave no ETR lineup, with or without ETR data, through the real notifications run."""
    return {
        "fetch_etr_data": lambda *_args, **_kwargs: ({}, {}, etr_data, None),
        "optimize_lineups": lambda *_args: ({}, None),
        "handle_notifications_and_changes": handle_notifications_and_changes,
    }


def test_a_run_with_no_etr_data_stays_quiet_while_another_run_is_solving(lock_path):
    factory, store = _factory(), _saved_state()
    before = store.load()

    def solve_while_the_next_run_starts(*_args):
        _run(factory, RunLock(lock_path), store, new_data=True, **_solved_nothing(etr_data=False))
        assert _checks(factory) == []
        assert store.load() == before
        return {}, None

    _run(factory, RunLock(lock_path), store, new_data=True, optimize_lineups=solve_while_the_next_run_starts)
    _run(factory, RunLock(lock_path), store, new_data=True, **_solved_nothing(etr_data=False))

    assert len(_checks(factory)) == 1


def test_new_etr_data_with_no_lineup_never_vouches_for_the_saved_one(lock_path):
    factory, store = _factory(), _saved_state()

    _run(factory, RunLock(lock_path), store, new_data=True, **_solved_nothing(etr_data=True))
    _run(factory, RunLock(lock_path), store, new_data=False)

    assert _checks(factory) == []


def test_a_run_holds_the_lock_from_before_its_etr_check_until_its_notifications_are_done(lock_path):
    factory, probe = _factory(), RunLock(lock_path)
    free: dict[str, bool] = {}

    def probing(step, result):
        def fake(*_args, **_kwargs):
            free[step] = probe.take_alone()
            probe.release()
            return result

        return fake

    _run(
        factory,
        RunLock(lock_path),
        _saved_state(),
        new_data=True,
        check_update_conditions=probing("etr check", (True, update_check())),
        handle_notifications_and_changes=probing("notifications", None),
        write_final_outputs=probing("final outputs", None),
    )

    assert free == {"etr check": False, "notifications": False, "final outputs": True}


def test_the_state_is_loaded_while_no_run_can_share_the_lock(lock_path):
    probe, shared = RunLock(lock_path, wait_seconds=0), []

    class Probed(InMemoryNotificationStateStore):
        def load(self):
            shared.append(probe.share())
            return super().load()

    _run(_factory(), RunLock(lock_path), Probed(_saved_state().load()), new_data=False)

    assert shared == [False]


@pytest.mark.parametrize("stuck", [True, False], ids=["held by a stuck check", "cannot be opened"])
def test_a_run_with_new_data_goes_on_without_the_lock_and_sends_no_check(tmp_path, lock_path, stuck, caplog):
    factory, holder = _factory(), RunLock(lock_path)
    lock = RunLock(lock_path if stuck else tmp_path / "missing" / "run.lock", wait_seconds=0.05)
    assert holder.take_alone()

    with caplog.at_level(logging.INFO):
        _run(factory, lock, _saved_state(), new_data=True)

    (kwargs,) = [kwargs for name, _args, kwargs in factory.rec.calls if name == "notify"]
    assert kwargs["lineup_check"].may_send is False
    assert "write_last" in factory.rec.names()
    assert ("LINEUP_RUN_LOCK_FAILED" in caplog.text) is not stuck


def test_a_run_with_nothing_new_and_no_lock_sends_nothing(tmp_path):
    factory = _factory()

    _run(factory, RunLock(tmp_path / "missing" / "run.lock"), _saved_state(), new_data=False)

    assert _checks(factory) == []


def test_without_the_lock_a_run_records_its_lineup_but_sends_no_check(tmp_path):
    slate_run = Slate(tmp_path)
    slate_run.morning_then(at(18, 50))
    slate_run.may_send = False

    slate_run.full_run()
    slate_run.saved_run()

    assert slate_run.check_messages() == []
    assert slate_run.etr_state()["lineup_check"]["teams"] == ["AAA", "BBB"]


def test_a_killed_run_does_not_leave_the_lock_held(lock_path):
    script = (
        "import sys, time\n"
        "from nba_sheet.services.run_lock import RunLock\n"
        "lock = RunLock(sys.argv[1])\n"
        "print(lock.share(), flush=True)\n"
        "time.sleep(60)\n"
    )
    lock = RunLock(lock_path)

    with subprocess.Popen([sys.executable, "-c", script, str(lock_path)], stdout=subprocess.PIPE, text=True) as child:
        assert child.stdout is not None
        assert child.stdout.readline() == "True\n"
        assert not lock.take_alone()
        child.kill()

    assert lock.take_alone()


def test_the_entry_point_locks_beside_the_notification_state(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(app_config, "optimized_lineups_path", lambda: tmp_path / "optimized_lineups.json")
    monkeypatch.setattr(cli_main, "run_pipeline", lambda deps, **_kwargs: seen.update(deps=deps))

    cli_main.main()
    assert seen["deps"].run_lock.share()

    assert not RunLock(tmp_path / "optimized_lineups.run.lock").take_alone()
    seen["deps"].run_lock.release()
