"""The NFL status entries are also written before the lineup solve (docs/etr-status.md)."""

import json
import logging
from datetime import UTC, datetime, timedelta
from functools import partial
from unittest.mock import Mock

import pytest

from nba_sheet.cli import main as cli_main
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.etr_nfl import publish_nfl_projections, report_nfl_status
from nba_sheet.services.etr_status import EtrStatus
from nba_sheet.services.implementations.etr.browser_login import acquire_lock
from nba_sheet.services.pipeline_types import PipelineSetup
from tests.etr_helpers import FakeClock
from tests.etr_nfl_helpers import HTML, NOW
from tests.pipeline_helpers import DepsFactory
from tests.typed_fixtures import run_config, services

SOURCES = ("main", "mini", "showdown")
WINDOW = NOW  # Saturday's 10 AM Main window opens
EARLIER = NOW - timedelta(days=1)


def _previous_entry(**overrides) -> dict:
    values = {
        "checkedAt": EARLIER,
        "lastResult": "failed",
        "updatedAt": EARLIER - timedelta(hours=1),
        "checks": "closed",
        "nextCheckAt": WINDOW,
        "writtenAt": NOW - timedelta(minutes=5),
        "overdueAt": NOW + timedelta(minutes=15),
        "changedAt": EARLIER - timedelta(hours=2),
    } | overrides
    return {k: v.astimezone(UTC).isoformat() if isinstance(v, datetime) else v for k, v in values.items()}


class _Run:
    """A full pipeline run with the real NFL step; ``at_solve`` is the status file when the solve starts."""

    def __init__(self, nfl_state, tmp_path, now) -> None:
        self.state = nfl_state
        self.clock = FakeClock(now)
        self.path = tmp_path / "etr_status.json"
        self.path.write_text(json.dumps({"version": 1, "sources": {n: _previous_entry() for n in SOURCES}}))
        self.etr = Mock(is_logged_in=True, terminal_failure=None, sign_in_counted=True)
        self.etr.get.return_value = Mock(text=HTML, status_code=200, url="https://establishtherun.com/x/")
        self.sheet = Mock()
        self.sheet.get_values_from_range.return_value = []
        self.sheet.get_ignored_players.return_value = []
        self.cooldown = EtrCooldown(nfl_state.cooldown_path, self.clock)
        self.factory = DepsFactory()
        self.at_solve: dict = {}
        self.etr_calls_at_solve: list = []
        self.claimed_at_solve = None
        self.during_solve = lambda: None

    def entries(self) -> dict:
        return json.loads(self.path.read_text())["sources"]

    def __call__(self, *, solve=True, **overrides) -> None:
        setup = PipelineSetup(
            config=run_config(),
            services=services(
                sheet=self.sheet,
                etr_service=self.etr,
                etr_cooldown=self.cooldown,
                etr_status=EtrStatus(self.path, self.clock),
                flabs_disabled=True,
            ),
        )
        base = self.factory.deps(allow_updates=solve)

        def optimize(*args):
            if self.path.is_file():
                self.at_solve = self.entries()
            self.etr_calls_at_solve = list(self.etr.mock_calls)
            self.claimed_at_solve = self.state.window_claimed(WINDOW.isoformat(), "Main")
            self.during_solve()
            return base.optimize_lineups(*args)

        wiring = {
            "setup_services_and_config": lambda _force: setup,
            "optimize_lineups": optimize,
            "report_nfl_status": partial(report_nfl_status, state=self.state),
            "write_nfl_projections": partial(publish_nfl_projections, state=self.state),
            "clock": self.clock,
        }
        deps = base._replace(**(wiring | overrides))
        cli_main.run_pipeline(deps, force_update=False, last_updated_file="unused.json")


@pytest.fixture
def run(nfl_state, tmp_path):
    return lambda now=NOW: _Run(nfl_state, tmp_path, now)


def test_an_owed_window_is_refreshed_before_the_solve_and_stays_owed(run):
    now = WINDOW + timedelta(minutes=4)
    pi = run(now)

    pi()

    for name in SOURCES:
        entry = pi.at_solve[name]
        assert entry["writtenAt"] == now.astimezone(UTC).isoformat()
        for key in ("checkedAt", "lastResult", "updatedAt", "changedAt"):
            assert entry[key] == _previous_entry()[key]
    main = pi.at_solve["main"]
    assert (main["checks"], main["nextCheckAt"]) == ("running", WINDOW.astimezone(UTC).isoformat())
    assert datetime.fromisoformat(main["overdueAt"]) == WINDOW + timedelta(minutes=20)


def test_the_early_report_does_not_contact_etr_and_the_nfl_step_still_checks_and_reports(run):
    pi = run()

    pi()

    assert (pi.etr_calls_at_solve, pi.claimed_at_solve) == ([], False)
    assert pi.etr.get.call_count == 1
    assert pi.entries()["main"]["lastResult"] == "ok"
    assert pi.entries()["main"]["checkedAt"] == NOW.astimezone(UTC).isoformat()


def test_the_early_report_touches_only_the_status_file(nfl_state, tmp_path):
    etr = Mock()
    path = tmp_path / "status" / "etr_status.json"
    path.parent.mkdir()
    cooldown = EtrCooldown(nfl_state.cooldown_path, FakeClock(NOW))
    before = sorted(tmp_path.iterdir())

    report_nfl_status(
        services(etr_service=etr, etr_cooldown=cooldown, etr_status=EtrStatus(path, FakeClock(NOW))), state=nfl_state
    )

    assert etr.mock_calls == []
    assert sorted(tmp_path.iterdir()) == before  # no claim, cooldown or attempt lock
    assert sorted(p.name for p in path.parent.iterdir()) == ["etr_status.json", "etr_status.lock"]


def test_a_run_that_skips_the_solve_only_reports_from_the_nfl_step(run):
    pi = run()
    early = Mock()

    pi(solve=False, report_nfl_status=early)

    assert early.mock_calls == []
    assert pi.entries()["main"]["checkedAt"] == NOW.astimezone(UTC).isoformat()


def test_a_result_an_overlapping_run_records_during_the_solve_is_kept(run):
    pi = run()

    def overlapping_run_checks_main():
        overlapping = services(
            sheet=pi.sheet, etr_service=pi.etr, etr_cooldown=pi.cooldown, etr_status=EtrStatus(pi.path, pi.clock)
        )
        publish_nfl_projections(overlapping, pi.clock(), state=pi.state)

    pi.during_solve = overlapping_run_checks_main

    pi()

    assert pi.etr.get.call_count == 1
    assert pi.entries()["main"]["lastResult"] == "ok"
    assert pi.entries()["main"]["checkedAt"] == NOW.astimezone(UTC).isoformat()


def test_a_status_lock_held_by_another_run_does_not_stop_the_run(run, caplog):
    pi = run()
    caplog.set_level(logging.ERROR)

    held = acquire_lock(str(pi.path.with_suffix(".lock")))
    assert held is not None
    with held:
        pi()

    assert "write_last" in pi.factory.rec.names()
    assert "ETR_STATUS_WRITE_SKIPPED" in caplog.text


def test_an_early_report_that_fails_does_not_stop_the_run(run, caplog):
    pi = run()
    pi.path.unlink()
    pi.path.mkdir()
    caplog.set_level(logging.ERROR)

    pi()

    assert "write_last" in pi.factory.rec.names()
    assert pi.etr.get.call_count == 1
    assert "ETR_STATUS_WRITE_FAILED" in caplog.text


def test_the_entry_point_wires_the_early_report(monkeypatch):
    run_pipeline = Mock()
    monkeypatch.setattr(cli_main, "run_pipeline", run_pipeline)

    cli_main.main()

    assert run_pipeline.call_args.args[0].report_nfl_status is report_nfl_status
