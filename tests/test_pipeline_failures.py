import pytest

from pipeline import PipelineDeps, run_pipeline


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
        self.tips = {"TIP": "tip"}
        self.matchups = {"MAT": "mat"}
        self.combined_values = ["combined_values"]
        self.combined_dict = {"combined_dict": True}

    def deps(self, **overrides):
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
                "etr_changed": True,
                "force_update": force_update,
            }

        def check(data):
            self.rec.record("check")
            return True

        def fetch_etr(data):
            self.rec.record("fetch_etr")
            return (self.etr_data, self.etr_all, True, "etr_dt")

        def fetch_flabs(data):
            self.rec.record("fetch_flabs")
            return (self.flabs_raw, "flabs_dt")

        def schedule(data):
            self.rec.record("schedule")
            return (self.tips, self.matchups)

        def enrich(a, b, tips, mats):
            self.rec.record("enrich")

        def write_etr(sheet, data, etr_changed, force, constraints_changed):
            self.rec.record("write_etr")

        def process(flabs, data_dict, etr_all, etr_available, tips, matchups):
            self.rec.record("process_flabs")
            return self.flabs_proc

        def write_flabs(sheet, flabs):
            self.rec.record("write_flabs")

        def create_combined(a, b):
            self.rec.record("create_combined")
            return (self.combined_values, self.combined_dict)

        def write_combined(sheet, values):
            self.rec.record("write_combined")

        def optimize(a, b, c, etr_available, setup_data, tips, matchups):
            self.rec.record("optimize")
            return {
                "ETR DK Points": {"Lineup": [], "Total DK Points": 0, "Total Salary": 0}
            }

        def notify(
            optimal,
            bot,
            required,
            ignored,
            conflicts,
            etr_available,
            combined,
            notify_lineups,
            send_notifications=True,
            **kwargs,
        ):
            self.rec.record("notify")

        def final_out(sheet, optimal, ignored, required):
            self.rec.record("final_out")

        def write_last(
            path,
            etr_last_updated,
            flabs_last_updated,
            required_players_signature,
            ignored_players_signature,
        ):
            self.rec.record("write_last")

        base = dict(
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
            handle_notifications_and_changes=notify,
            write_final_outputs=final_out,
            write_last_updated=write_last,
        )
        base.update(overrides)
        return PipelineDeps(**base)


def test_pipeline_fetch_etr_failure_stops_pipeline():
    factory = _DepsFactory()

    def fetch_etr(_data):
        factory.rec.record("fetch_etr")
        raise RuntimeError("etr down")

    deps = factory.deps(fetch_etr_data=fetch_etr)

    with pytest.raises(RuntimeError, match="etr down"):
        run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names() == ["setup", "check", "fetch_etr"]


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


def test_pipeline_notification_failure_aborts_before_final_outputs():
    factory = _DepsFactory()

    def notify(*_args, **_kwargs):
        factory.rec.record("notify")
        raise RuntimeError("notify failed")

    class _Logger:
        def __init__(self):
            self.calls = []

        def exception(self, msg, *args):
            self.calls.append((msg, args))

    logger = _Logger()

    deps = factory.deps(handle_notifications_and_changes=notify)

    import pipeline as pipeline_module

    orig_logger = pipeline_module.logging.getLogger

    def fake_get_logger(_name):
        return logger

    pipeline_module.logging.getLogger = fake_get_logger
    try:
        with pytest.raises(RuntimeError, match="notify failed"):
            run_pipeline(deps, force_update=False, last_updated_file="last.json")
    finally:
        pipeline_module.logging.getLogger = orig_logger

    assert "final_out" not in factory.rec.names()
    assert "write_last" not in factory.rec.names()
    assert logger.calls
    msg, args = logger.calls[0]
    assert msg.startswith("NOTIFICATION_FAILURE")
    assert args[0] is True
    assert args[2] is True
    assert args[3] == "last.json"
