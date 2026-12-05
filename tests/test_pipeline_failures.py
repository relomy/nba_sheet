from datetime import datetime, timezone
from typing import Any, Callable, cast
from unittest.mock import Mock

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.pipeline import HandleNotificationsAndChanges, PipelineDeps, run_pipeline
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.lineup_handler import NotificationStateStore
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.projections_pipeline import write_etr_sheet
from nba_sheet.services.topn_structure_notification_state import TopNNotificationStateStore
from nba_sheet.services.types import EtrTopNAnalysis, NotifyLineups, OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    InMemoryTopNNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)


class _Recorder:
    def __init__(self):
        self.calls = []

    def record(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))

    def names(self):
        return [c[0] for c in self.calls]


class _DepsFactory:
    def __init__(self):
        self.rec = _Recorder()
        self.sheet = object()
        self.bot = object()
        self.etr_data = {"etr": True}
        self.etr_all = {"etr_all": True}
        self.flabs_raw = {"flabs": True}
        self.flabs_proc = {"flabs_proc": True}
        self.flabs_all = {"flabs_all": True}
        self.tips = {"TIP": datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)}
        self.matchups = {"MAT": "mat"}
        self.combined_values = ["combined_values"]
        self.combined_dict = {"combined_dict": True}
        self.combined_all = {"combined_all": True}

    def deps(self, **overrides):
        fns = {}
        fns.update(self._fns_0(True, True))
        fns.update(self._fns_1(True, True))
        fns.update(self._fns_2(True, True))
        setup = fns["setup"]
        check = fns["check"]
        fetch_etr = fns["fetch_etr"]
        fetch_flabs = fns["fetch_flabs"]
        schedule = fns["schedule"]
        enrich = fns["enrich"]
        write_etr = fns["write_etr"]
        process = fns["process"]
        write_flabs = fns["write_flabs"]
        create_combined = fns["create_combined"]
        write_combined = fns["write_combined"]
        optimize = fns["optimize"]
        notify = fns["notify"]
        final_out = fns["final_out"]
        write_last = fns["write_last"]
        base: dict[str, Any] = dict(
            setup_services_and_config=setup,
            check_update_conditions=check,
            fetch_etr_data=fetch_etr,
            fetch_flabs_data=fetch_flabs,
            get_schedule_data=schedule,
            enrich_with_schedule=enrich,
            write_etr_sheet=write_etr,
            process_flabs_projections=process,
            write_flabs_sheet=write_flabs,
            create_combined_projections=create_combined,
            write_combined_sheet=write_combined,
            optimize_lineups=optimize,
            handle_notifications_and_changes=cast(HandleNotificationsAndChanges, notify),
            write_final_outputs=cast(FinalOutputsWriter, final_out),
            write_last_updated=write_last,
            write_browser_snapshot=lambda *_args: None,
            notification_state_store=InMemoryNotificationStateStore(),
            topn_notification_state_store=InMemoryTopNNotificationStateStore(),
            clock=FixedClock(),
        )
        base.update(overrides)
        return PipelineDeps(**base)

    def _fns_0(self, send_notifications, allow_updates):
        def setup(force_update):
            self.rec.record("setup", force_update)
            return {
                "sheet": self.sheet,
                "bot": self.bot,
                "required_players": ["Req"],
                "ignored_players": ["Skip"],
                "constraint_conflicts": [],
                "required_players_signature": "Req",
                "ignored_players_signature": "Skip",
                "constraints_changed": True,
                "notify_lineups": {"ETR DK Points": True},
                "send_notifications": True,
                "lineup_notification_delta_threshold": 0.5,
                "topn_structure_notification_enabled": True,
                "topn_structure_notification_cooldown_minutes": 15,
                "topn_structure_exposure_move_threshold": 20.0,
                "topn_structure_stabilization_runs": 2,
                "topn_structure_movers_count": 5,
                "topn_structure_movers_hard_cap": 7,
                "topn_structure_tier_max_names": 8,
                "discord_components_v2": True,
                "spreadsheet_id": "sheet-id",
                "etr_changed": True,
                "force_update": force_update,
            }

        def check(data):
            self.rec.record("check")
            return True

        def fetch_etr(data):
            self.rec.record("fetch_etr")
            return (
                self.etr_data,
                self.etr_all,
                True,
                datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc),
            )

        def fetch_flabs(data):
            self.rec.record("fetch_flabs")
            return (self.flabs_raw, datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc))

        def schedule(data):
            self.rec.record("schedule")
            return (self.tips, self.matchups)

        return {
            "setup": setup,
            "check": check,
            "fetch_etr": fetch_etr,
            "fetch_flabs": fetch_flabs,
            "schedule": schedule,
        }

    def _fns_1(self, send_notifications, allow_updates):
        def enrich(a, b, tips, mats):
            self.rec.record("enrich")

        def write_etr(sheet, data, etr_changed, force, constraints_changed):
            self.rec.record("write_etr")

        def process(flabs, data_dict, etr_all, etr_available, tips, matchups):
            self.rec.record("process_flabs")
            return (self.flabs_proc, self.flabs_all)

        def write_flabs(sheet, flabs):
            self.rec.record("write_flabs")

        def create_combined(a, b):
            self.rec.record("create_combined")
            return (self.combined_values, self.combined_dict, self.combined_all)

        return {
            "enrich": enrich,
            "write_etr": write_etr,
            "process": process,
            "write_flabs": write_flabs,
            "create_combined": create_combined,
        }

    def _fns_2(self, send_notifications, allow_updates):
        def write_combined(sheet, values):
            self.rec.record("write_combined")

        def optimize(a, b, c, etr_available, setup_data, tips, matchups):
            self.rec.record("optimize")
            return (
                {"ETR DK Points": {"Lineup": [], "Total ETR DK Points": 0, "Total Salary": 0}},
                None,
            )

        def notify(
            optimal: OptimalLineups,
            bot: WebhookSender,
            required: list[str],
            ignored: list[str],
            conflicts: list[str],
            etr_available: bool,
            combined: ProjectionTable,
            notify_lineups: NotifyLineups,
            send_notifications: bool = False,
            etr_last_updated: datetime | None = None,
            flabs_last_updated: datetime | None = None,
            flabs_status: str = "available",
            lineup_notification_delta_threshold: float = 0.0,
            *,
            state_store: NotificationStateStore,
            topn_state_store: TopNNotificationStateStore,
            clock: Callable[[], datetime],
            etr_dict: ProjectionTable | None = None,
            flabs_dict: ProjectionTable | None = None,
            combined_all_dict: ProjectionTable,
            etr_topn_analysis: EtrTopNAnalysis | None = None,
            topn_structure_notification_enabled: bool = True,
            topn_structure_notification_cooldown_minutes: int = 15,
            topn_structure_exposure_move_threshold: float = 20.0,
            topn_structure_stabilization_runs: int = 2,
            topn_structure_movers_count: int = 5,
            topn_structure_movers_hard_cap: int = 7,
            topn_structure_tier_max_names: int = 8,
            discord_components_v2: bool = False,
            spreadsheet_id: str = "",
        ) -> None:
            self.rec.record(
                "notify",
                etr_topn_analysis=etr_topn_analysis,
                topn_structure_notification_enabled=topn_structure_notification_enabled,
                topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
                topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
                topn_structure_stabilization_runs=topn_structure_stabilization_runs,
                topn_structure_movers_count=topn_structure_movers_count,
                topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
                topn_structure_tier_max_names=topn_structure_tier_max_names,
                discord_components_v2=discord_components_v2,
                spreadsheet_id=spreadsheet_id,
            )

        def final_out(
            sheet,
            optimal,
            *,
            etr_topn_analysis=None,
            ignored_players,
            required_players,
        ):
            self.rec.record(
                "final_out",
                sheet,
                optimal,
                etr_topn_analysis=etr_topn_analysis,
                ignored_players=ignored_players,
                required_players=required_players,
            )

        def write_last(
            path,
            etr_last_updated,
            flabs_last_updated,
            required_players_signature,
            ignored_players_signature,
        ):
            self.rec.record("write_last")

        return {
            "write_combined": write_combined,
            "optimize": optimize,
            "notify": notify,
            "final_out": final_out,
            "write_last": write_last,
        }


def test_pipeline_fetch_etr_failure_stops_pipeline():
    factory = _DepsFactory()

    def fetch_etr(_data):
        factory.rec.record("fetch_etr")
        raise RuntimeError("etr down")

    deps = factory.deps(fetch_etr_data=fetch_etr)

    with pytest.raises(RuntimeError, match="etr down"):
        run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names() == ["setup", "check", "fetch_etr"]


@pytest.mark.parametrize(
    ("etr_changed", "force_update", "constraints_changed"),
    [(True, False, False), (False, True, False), (False, False, True)],
)
@pytest.mark.parametrize("projections", [{}, {"Player A": {"DK Salary": "0"}}])
def test_pipeline_preserves_etr_sheet_when_projections_unavailable(
    etr_changed, force_update, constraints_changed, projections
):
    factory = _DepsFactory()
    factory.sheet = Mock()
    base_setup = factory.deps().setup_services_and_config

    def setup(force):
        data = base_setup(force)
        data["etr_changed"] = etr_changed
        data["constraints_changed"] = constraints_changed
        return data

    deps = factory.deps(
        setup_services_and_config=setup,
        fetch_etr_data=lambda _data: (projections, projections, bool(projections), None),
        fetch_flabs_data=lambda _data: ({}, None),
        write_etr_sheet=write_etr_sheet,
    )

    run_pipeline(deps, force_update=force_update, last_updated_file="last.json")

    factory.sheet.clear_sheet_range.assert_not_called()
    factory.sheet.write_values_to_sheet_range.assert_not_called()
    factory.sheet.add_last_updated_timestamp.assert_not_called()


def test_write_etr_sheet_updates_when_projections_available():
    sheet = Mock()
    projections = {"Player A": {"DK Salary": "8500", "DK Points": 42.5}}

    write_etr_sheet(sheet, projections, etr_changed=True, force_update=False, constraints_changed=False)

    sheet.clear_sheet_range.assert_called_once_with("A3:K999", sheet_name="ETR Projections")
    values = sheet.write_values_to_sheet_range.call_args.args[0]
    assert len(values) == 2
    assert values[1][1] == "Player A"
    assert values[1][3] == 8500
    assert values[1][5] == 42.5
    sheet.add_last_updated_timestamp.assert_called_once_with(sheet_name="ETR Projections", cell="A1")


def test_pipeline_schedule_failure_stops_pipeline():
    factory = _DepsFactory()

    def schedule(_data):
        factory.rec.record("schedule")
        raise RuntimeError("schedule down")

    deps = factory.deps(get_schedule_data=schedule)

    with pytest.raises(RuntimeError, match="schedule down"):
        run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names() == [
        "setup",
        "check",
        "fetch_etr",
        "fetch_flabs",
        "schedule",
    ]


def test_pipeline_write_etr_failure_stops_pipeline():
    factory = _DepsFactory()

    def write_etr(*_args, **_kwargs):
        factory.rec.record("write_etr")
        raise RuntimeError("sheet write failed")

    deps = factory.deps(write_etr_sheet=write_etr)

    with pytest.raises(RuntimeError, match="sheet write failed"):
        run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names() == [
        "setup",
        "check",
        "fetch_etr",
        "fetch_flabs",
        "schedule",
        "enrich",
        "write_etr",
    ]


def test_pipeline_notification_send_failure_still_writes_final_outputs(caplog):
    factory = _DepsFactory()
    factory.sheet = Mock()
    factory.bot = RecordingSender(fail_on_calls=(1, 2))  # the card, then its text fallback
    factory.etr_data = {}
    factory.etr_all = {}
    factory.flabs_all = {}
    factory.combined_dict = {}
    factory.combined_all = {}

    def optimize(a, b, c, etr_available, setup_data, tips, matchups):
        factory.rec.record("optimize")
        return ({"ETR DK Points": opto("ETR DK Points", [lineup_entry("ETR DK Points", "A", "PG", 50.0)])}, None)

    deps = factory.deps(optimize_lineups=optimize, handle_notifications_and_changes=handle_notifications_and_changes)

    caplog.set_level("ERROR")
    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names()[-2:] == ["final_out", "write_last"]
    assert [r.getMessage() for r in caplog.records if "NOTIFICATION_FAILURE" in r.getMessage()] == [
        "NOTIFICATION_FAILURE notification=ETR DK Points error=send 2 failed"
    ]
