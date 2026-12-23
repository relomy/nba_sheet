"""The pipeline saves the run's results best-effort after the last-updated write; it builds no snapshot."""

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

from nba_sheet.pipeline import PipelineDeps, run_pipeline
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.pipeline_types import PipelineSetup
from nba_sheet.services.run_results import RunResults
from nba_sheet.services.types import LineupResult, ProjectionTable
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
TOPN: Any = {"requested_count": 3, "ranked_lineups": [ETR_OPTO], "warning": None}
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
            "optimize_lineups": lambda *_args: ({"ETR DK Points": ETR_OPTO}, TOPN),
            "handle_notifications_and_changes": self.recorder("notify"),
            "write_final_outputs": cast(FinalOutputsWriter, self.recorder("final_out")),
            "write_last_updated": self.recorder("write_last"),
            "save_run_results": self.recorder("save_results"),
            "notification_state_store": InMemoryNotificationStateStore(),
            "topn_notification_state_store": InMemoryTopNNotificationStateStore(),
            "clock": self.clock,
        }
        base.update(overrides)
        return PipelineDeps(**base)


def test_results_saved_after_last_updated_with_the_runs_data():
    run = _Run()

    run_pipeline(run.deps(), force_update=False, last_updated_file="last.json")

    assert run.names() == ["write_etr", "notify", "final_out", "write_last", "save_results"]
    assert run.calls[-1][1] == (RunResults(ETR_TABLE, ETR_OPTO, TOPN, ETR_UPDATED, False, TIPOFFS, run.clock()),)


def test_fallback_etr_update_time_is_saved_with_the_results():
    run = _Run()
    check = replace(CHECK, etr_updated_at_is_fallback=True)

    run_pipeline(
        run.deps(check_update_conditions=lambda _config, _services, _now: (True, check)),
        force_update=False,
        last_updated_file="last.json",
    )

    saved = run.calls[-1][1][0]
    assert saved.etr_updated_at_is_fallback is True


def test_raising_save_is_logged_and_swallowed(caplog):
    run = _Run()

    def explode(*_args: Any) -> None:
        run.calls.append(("save_results", ()))
        raise ValueError("Snapshot timestamps must be timezone-aware")

    run_pipeline(run.deps(save_run_results=explode), force_update=False, last_updated_file="last.json")

    assert run.names() == ["write_etr", "notify", "final_out", "write_last", "save_results"]
    assert "RUN_RESULTS_SAVE_FAILED" in caplog.text
    assert "timezone-aware" in caplog.text


def test_nothing_saved_on_early_return_runs():
    run = _Run()

    run_pipeline(
        run.deps(check_update_conditions=lambda _config, _services, _now: (False, CHECK)),
        force_update=False,
        last_updated_file="last.json",
    )

    assert run.names() == []
