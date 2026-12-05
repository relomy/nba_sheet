"""Shared fakes for the run_pipeline tests: a recorded PipelineDeps bundle."""

from datetime import datetime
from typing import Callable, cast

from dfs_common.discord import WebhookSender

from nba_sheet.pipeline import HandleNotificationsAndChanges, PipelineDeps
from nba_sheet.services.final_outputs import FinalOutputsWriter
from nba_sheet.services.lineup_handler import NotificationStateStore
from nba_sheet.services.topn_structure_notification_state import TopNNotificationStateStore
from nba_sheet.services.types import EtrTopNAnalysis, NotifyLineups, OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryNotificationStateStore,
    InMemoryTopNNotificationStateStore,
)

ETR_ANALYSIS = {
    "requested_count": 5,
    "found_count": 3,
    "min_lineup_diff": 2,
    "must_have_min_appearances": 4,
    "core_locks": ["PG1"],
    "must_haves": [],
    "strong_pool": ["PG2"],
    "exposures": [
        {
            "name": "PG1",
            "team": "ABC",
            "position": "PG",
            "appearances": 3,
            "exposure_pct": 100.0,
            "avg_points": 50.0,
        }
    ],
    "ranked_lineups": [{"Lineup": [], "Total Salary": 0, "Total ETR DK Points": 0}],
    "warning": "Requested 5 ETR Top-N lineups but found 3.",
}


class _Recorder:
    def __init__(self):
        self.calls = []

    def record(self, name, *args, **kwargs):
        self.calls.append((name, args, kwargs))
        return args, kwargs

    def names(self):
        return [c[0] for c in self.calls]


class _SheetFake:
    def __init__(self, rec):
        self.rec = rec

    def write_lineups(self, *args, **kwargs):
        self.rec.record("write_lineups", *args, **kwargs)

    def write_ignored_players(self, *args, **kwargs):
        self.rec.record("write_ignored_players", *args, **kwargs)

    def write_required_players(self, *args, **kwargs):
        self.rec.record("write_required_players", *args, **kwargs)

    def add_last_updated_timestamp(self, *args, **kwargs):
        self.rec.record("add_last_updated", *args, **kwargs)

    def get_ignored_players(self):
        return ["Skip"]


class _BotFake:
    def __init__(self, rec):
        self.rec = rec

    def send_message(self, message):
        self.rec.record("send_message", message)


class _DepsFactory:
    def __init__(self):
        self.rec = _Recorder()
        self.sheet = _SheetFake(self.rec)
        self.bot = _BotFake(self.rec)
        # Sentinels
        self.etr_data = {"p": {}}
        self.etr_all = {"p_all": {}}
        self.flabs_raw = {"f": {}}
        self.flabs_proc = {"f_proc": {}}
        self.flabs_all = {"f_all": {}}
        self.tips = {"TIP": "tip"}
        self.matchups = {"MAT": "mat"}
        self.combined_values = ["combined_values"]
        self.combined_dict = {"combined_dict": True}
        self.combined_all = {"combined_all": True}
        self.etr_topn_analysis = ETR_ANALYSIS
        self.state_store = InMemoryNotificationStateStore()
        self.topn_state_store = InMemoryTopNNotificationStateStore()
        self.clock = FixedClock()

    def deps(self, send_notifications=True, allow_updates=True):
        fns = {}
        fns.update(self._fns_0(send_notifications, allow_updates))
        fns.update(self._fns_1(send_notifications, allow_updates))
        fns.update(self._fns_2(send_notifications, allow_updates))
        return PipelineDeps(
            setup_services_and_config=fns["setup"],
            check_update_conditions=fns["check"],
            fetch_etr_data=fns["fetch_etr"],
            fetch_flabs_data=fns["fetch_flabs"],
            get_schedule_data=fns["schedule"],
            enrich_with_schedule=fns["enrich"],
            write_etr_sheet=fns["write_etr"],
            process_flabs_projections=fns["process"],
            write_flabs_sheet=fns["write_flabs"],
            create_combined_projections=fns["create_combined"],
            write_combined_sheet=fns["write_combined"],
            optimize_lineups=fns["optimize"],
            handle_notifications_and_changes=cast(HandleNotificationsAndChanges, fns["notify"]),
            write_final_outputs=cast(FinalOutputsWriter, fns["final_out"]),
            write_last_updated=fns["write_last"],
            write_browser_snapshot=lambda *_args: None,
            notification_state_store=self.state_store,
            topn_notification_state_store=self.topn_state_store,
            clock=self.clock,
        )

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
                "send_notifications": send_notifications,
                "lineup_notification_delta_threshold": 0.5,
                "top_lineups_count": 5,
                "must_have_min_appearances": 4,
                "min_lineup_diff": 2,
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
                "flabs_service": object(),
                "flabs_disabled": False,
                "force_update": force_update,
            }

        def check(data):
            self.rec.record("check")
            return allow_updates

        def fetch_etr(data):
            self.rec.record("fetch_etr", data)
            return (self.etr_data, self.etr_all, True, "etr_dt")

        def fetch_flabs(data):
            self.rec.record("fetch_flabs", data)
            return (self.flabs_raw, "flabs_dt")

        def schedule(data):
            self.rec.record("schedule", data)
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
            self.rec.record("enrich", a, b, tips, mats)

        def write_etr(sheet, data, etr_changed, force, constraints_changed):
            self.rec.record("write_etr", sheet, data, etr_changed, force, constraints_changed)

        def process(flabs, data_dict, etr_all, etr_available, tips, matchups):
            self.rec.record("process_flabs", flabs, data_dict, etr_all, etr_available, tips, matchups)
            return (self.flabs_proc, self.flabs_all)

        def write_flabs(sheet, flabs):
            self.rec.record("write_flabs", sheet, flabs)

        def create_combined(a, b):
            self.rec.record("create_combined", a, b)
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
            self.rec.record("write_combined", sheet, values)

        def optimize(a, b, c, etr_available, setup_data, tips, matchups):
            self.rec.record("optimize", a, b, c, etr_available, setup_data, tips, matchups)
            return (
                {"ETR DK Points": {"Lineup": [], "Total ETR DK Points": 0, "Total Salary": 0}},
                self.etr_topn_analysis,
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
                optimal,
                bot,
                required,
                ignored,
                conflicts,
                etr_available,
                combined,
                notify_lineups,
                send_notifications,
                etr_last_updated,
                flabs_last_updated,
                flabs_status,
                lineup_notification_delta_threshold,
                state_store=state_store,
                topn_state_store=topn_state_store,
                clock=clock,
                etr_dict=etr_dict,
                flabs_dict=flabs_dict,
                combined_all_dict=combined_all_dict,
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
            self.rec.record(
                "write_last",
                path,
                etr_last_updated,
                flabs_last_updated,
                required_players_signature,
                ignored_players_signature,
            )

        return {
            "write_combined": write_combined,
            "optimize": optimize,
            "notify": notify,
            "final_out": final_out,
            "write_last": write_last,
        }
