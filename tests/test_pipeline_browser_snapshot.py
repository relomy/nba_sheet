"""The pipeline writes the browser snapshot best-effort after the last-updated write."""

import logging
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

from nba_sheet.pipeline import PipelineDeps, run_pipeline
from nba_sheet.services import run_setup
from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs
from nba_sheet.services.browser_snapshot_writer import write_browser_snapshot
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.pipeline_types import PipelineSetup, RunConfig, Services, UpdateCheck
from nba_sheet.services.providers.etr_provider import EtrProvider
from nba_sheet.services.types import LineupResult, ProjectionTable
from tests.clock_lock import FIXED_NOW
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    InMemoryTopNNotificationStateStore,
    quiet_notification_settings,
)
from tests.typed_fixtures import run_config, services, update_check

ETR_UPDATED = datetime(2026, 12, 4, 21, 30, tzinfo=UTC)
ETR_TABLE: ProjectionTable = {"Alpha": {"Name": "Alpha"}}
ETR_OPTO: LineupResult = {
    "Lineup": [{"Name": "Alpha", "Position": "PG"}],
    "Total ETR DK Points": 50.0,
    "Total Salary": 9000,
}
TIPOFFS = {"BOS": datetime(2026, 12, 5, 0, 0, tzinfo=UTC)}


class _SheetFake:
    def get_ignored_players(self) -> list[str]:
        return []


SETUP = PipelineSetup(
    config=run_config(
        notification_settings=quiet_notification_settings(
            notify_lineups={}, spreadsheet_id="sheet-id", topn=TopNNotificationSettings(enabled=False)
        ),
    ),
    services=services(sheet=_SheetFake(), bot=object(), flabs_service=object()),
)
CHECK = update_check(etr_changed=True, last_updated_on_etr=ETR_UPDATED)


class _Run:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.clock = FixedClock(datetime(2026, 12, 4, 22, 0, tzinfo=UTC))

    def recorder(self, name: str, result: Any = None):
        def record(*args: Any, **_kwargs: Any) -> Any:
            self.calls.append((name, args))
            return result

        return record

    def names(self) -> list[str]:
        return [name for name, _ in self.calls]

    def deps(self, **overrides: Any) -> PipelineDeps:
        base: dict[str, Any] = {
            "setup_services_and_config": lambda _force: SETUP,
            "check_update_conditions": lambda _config, _services, _now: (True, CHECK),
            "fetch_etr_data": lambda *_args, **_kwargs: (ETR_TABLE, ETR_TABLE, True, ETR_UPDATED),
            "fetch_flabs_data": lambda *_args, **_kwargs: ({}, None),
            "get_schedule_data": lambda _updated, _now: (TIPOFFS, {}),
            "enrich_with_schedule": lambda *_args: None,
            "write_etr_sheet": self.recorder("write_etr"),
            "process_flabs_projections": lambda *_args: ({}, {}),
            "write_flabs_sheet": self.recorder("write_flabs"),
            "create_combined_projections": lambda *_args: ([], {}, {}),
            "write_combined_sheet": self.recorder("write_combined"),
            "optimize_lineups": lambda *_args: ({"ETR DK Points": ETR_OPTO}, None),
            "handle_notifications_and_changes": self.recorder("notify"),
            "write_final_outputs": cast(FinalOutputsWriter, self.recorder("final_out")),
            "write_last_updated": self.recorder("write_last"),
            "write_browser_snapshot": self.recorder("write_snapshot"),
            "notification_state_store": InMemoryNotificationStateStore(),
            "topn_notification_state_store": InMemoryTopNNotificationStateStore(),
            "clock": self.clock,
        }
        base.update(overrides)
        return PipelineDeps(**base)


def test_snapshot_written_after_last_updated_with_the_runs_etr_data():
    run = _Run()

    run_pipeline(run.deps(), force_update=False, last_updated_file="last.json")

    assert run.names() == ["write_etr", "notify", "final_out", "write_last", "write_snapshot"]
    snapshot_args = run.calls[-1][1]
    assert snapshot_args == (BrowserSnapshotInputs(ETR_TABLE, ETR_OPTO, ETR_UPDATED, TIPOFFS, run.clock()),)


def test_fallback_etr_update_time_is_passed_to_snapshot_writer():
    run = _Run()
    check = replace(CHECK, etr_updated_at_is_fallback=True)

    run_pipeline(
        run.deps(check_update_conditions=lambda _config, _services, _now: (True, check)),
        force_update=False,
        last_updated_file="last.json",
    )

    snapshot_args = run.calls[-1][1]
    assert snapshot_args == (
        BrowserSnapshotInputs(ETR_TABLE, ETR_OPTO, ETR_UPDATED, TIPOFFS, run.clock(), etr_updated_at_is_fallback=True),
    )


def test_raising_snapshot_writer_is_logged_and_swallowed(caplog):
    run = _Run()

    def explode(*_args: Any) -> None:
        run.calls.append(("write_snapshot", ()))
        raise ValueError("Snapshot timestamps must be timezone-aware")

    run_pipeline(run.deps(write_browser_snapshot=explode), force_update=False, last_updated_file="last.json")

    assert run.names() == ["write_etr", "notify", "final_out", "write_last", "write_snapshot"]
    assert "BROWSER_SNAPSHOT_FAILED" in caplog.text
    assert "timezone-aware" in caplog.text


def test_no_snapshot_on_early_return_runs():
    run = _Run()

    run_pipeline(
        run.deps(check_update_conditions=lambda _config, _services, _now: (False, CHECK)),
        force_update=False,
        last_updated_file="last.json",
    )

    assert run.names() == []


def test_failed_etr_fetch_without_previous_timestamp_skips_snapshot(monkeypatch, tmp_path, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(EtrProvider, "_fetch_usable_projections", lambda _self, _attempt: None)
    setup = PipelineSetup(
        config=replace(SETUP.config, force_update=True, last_updated_etr=None, last_updated_flabs=None),
        services=replace(SETUP.services, flabs_disabled=True, etr_service=cast(Any, object())),
    )
    checks: list[UpdateCheck] = []

    def recording_check(config: RunConfig, svc: Services, _now: datetime) -> tuple[bool, UpdateCheck]:
        should_run, check = run_setup.check_update_conditions(config, svc, now=FIXED_NOW)
        checks.append(check)
        return should_run, check

    path = tmp_path / "snapshot.json"
    path.write_text("previous")
    run = _Run()
    run_pipeline(
        run.deps(
            setup_services_and_config=lambda _force: setup,
            check_update_conditions=recording_check,
            write_browser_snapshot=lambda inputs: write_browser_snapshot(path, inputs),
        ),
        force_update=True,
        last_updated_file="last.json",
    )

    assert checks[0].etr_updated_at_is_fallback is True
    assert path.read_text() == "previous"
    assert "BROWSER_SNAPSHOT_SKIPPED reason=etr_update_time_fallback" in caplog.text
