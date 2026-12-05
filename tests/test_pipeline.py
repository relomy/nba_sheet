from nba_sheet.pipeline import run_pipeline
from tests.pipeline_helpers import _DepsFactory


def test_pipeline_contract_data_flow_and_order():
    factory = _DepsFactory()
    deps = factory.deps()

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    names = factory.rec.names()
    assert names == [
        "setup",
        "check",
        "fetch_etr",
        "fetch_flabs",
        "schedule",
        "enrich",
        "write_etr",
        "process_flabs",
        "write_flabs",
        "create_combined",
        "write_combined",
        "optimize",
        "notify",
        "final_out",
        "write_last",
    ]

    calls = factory.rec.calls

    def call_named(name: str):
        return next(c for c in calls if c[0] == name)

    # Data flow assertions
    write_etr_call = call_named("write_etr")
    assert write_etr_call[1][1] is factory.etr_data  # data_dict
    assert write_etr_call[1][4] is True  # constraints_changed

    proc = call_named("process_flabs")
    assert proc[1][0] is factory.flabs_raw
    assert proc[1][1] is factory.etr_data
    assert proc[1][2] is factory.etr_all
    assert proc[1][4] is factory.tips
    assert proc[1][5] is factory.matchups

    opt = call_named("optimize")
    assert opt[1][0] is factory.etr_data
    assert opt[1][1] is factory.combined_dict
    assert opt[1][2] is factory.flabs_proc
    assert opt[1][3] is True
    assert opt[1][4]["required_players"] == ["Req"]
    assert opt[1][5] is factory.tips
    assert opt[1][6] is factory.matchups

    notify_call = call_named("notify")
    assert notify_call[1][0]["ETR DK Points"]["Lineup"] == []
    assert notify_call[1][1] is factory.bot
    assert notify_call[1][2] == ["Req"]
    assert notify_call[1][3] == ["Skip"]
    assert notify_call[1][4] == []
    assert notify_call[1][6] is factory.combined_dict
    assert notify_call[1][7] == {"ETR DK Points": True}
    assert notify_call[1][8] is True
    assert notify_call[1][9] == "etr_dt"
    assert notify_call[1][10] == "flabs_dt"
    assert notify_call[1][11] == "available"
    assert notify_call[1][12] == 0.5
    assert notify_call[2]["etr_topn_analysis"] is factory.etr_topn_analysis
    assert notify_call[2]["topn_structure_notification_enabled"] is True
    assert notify_call[2]["topn_structure_notification_cooldown_minutes"] == 15
    assert notify_call[2]["topn_structure_exposure_move_threshold"] == 20.0
    assert notify_call[2]["topn_structure_stabilization_runs"] == 2
    assert notify_call[2]["topn_structure_movers_count"] == 5
    assert notify_call[2]["topn_structure_movers_hard_cap"] == 7
    assert notify_call[2]["topn_structure_tier_max_names"] == 8

    final_out = call_named("final_out")
    assert final_out[1] == (
        factory.sheet,
        {"ETR DK Points": {"Lineup": [], "Total ETR DK Points": 0, "Total Salary": 0}},
    )
    assert final_out[2] == {
        "etr_topn_analysis": factory.etr_topn_analysis,
        "ignored_players": ["Skip"],
        "required_players": ["Req"],
    }
    assert final_out[2]["etr_topn_analysis"]["requested_count"] == 5
    assert final_out[2]["etr_topn_analysis"]["warning"] == "Requested 5 ETR Top-N lineups but found 3."

    last = call_named("write_last")
    assert last[1][0] == "last.json"
    assert last[1][1] == "etr_dt"
    assert last[1][2] == "flabs_dt"
    assert last[1][3] == "Req"
    assert last[1][4] == "Skip"


def test_pipeline_exits_when_no_update_needed():
    factory = _DepsFactory()
    deps = factory.deps(allow_updates=False)

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names() == ["setup", "check"]


def test_pipeline_notifications_flag_passes_through():
    factory = _DepsFactory()
    deps = factory.deps(send_notifications=False)

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    notify_call = [c for c in factory.rec.calls if c[0] == "notify"][0]
    assert notify_call[1][8] is False
    assert notify_call[1][9] == "etr_dt"
    assert notify_call[1][10] == "flabs_dt"
    assert notify_call[1][11] == "available"
    assert notify_call[1][12] == 0.5
    assert notify_call[2]["etr_topn_analysis"] is factory.etr_topn_analysis
    assert notify_call[2]["topn_structure_notification_enabled"] is True
    assert notify_call[2]["topn_structure_notification_cooldown_minutes"] == 15
    assert notify_call[2]["topn_structure_exposure_move_threshold"] == 20.0
    assert notify_call[2]["topn_structure_stabilization_runs"] == 2
    assert notify_call[2]["topn_structure_movers_count"] == 5
    assert notify_call[2]["topn_structure_movers_hard_cap"] == 7
    assert notify_call[2]["topn_structure_tier_max_names"] == 8


def test_pipeline_passes_disabled_flabs_state_to_notifications_and_persistence():
    factory = _DepsFactory()

    def setup(force_update):
        data = factory.deps().setup_services_and_config(force_update)
        data["flabs_disabled"] = True
        return data

    def fetch_flabs(_data):
        factory.rec.record("fetch_flabs", _data)
        return ({}, None)

    deps = factory.deps()._replace(
        setup_services_and_config=setup,
        fetch_flabs_data=fetch_flabs,
    )

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    notify_call = [c for c in factory.rec.calls if c[0] == "notify"][0]
    assert notify_call[1][10] is None
    assert notify_call[1][11] == "disabled"
    assert notify_call[1][12] == 0.5
    assert notify_call[2]["etr_topn_analysis"] is factory.etr_topn_analysis
    assert notify_call[2]["topn_structure_notification_enabled"] is True
    assert notify_call[2]["topn_structure_notification_cooldown_minutes"] == 15
    assert notify_call[2]["topn_structure_exposure_move_threshold"] == 20.0
    assert notify_call[2]["topn_structure_stabilization_runs"] == 2
    assert notify_call[2]["topn_structure_movers_count"] == 5
    assert notify_call[2]["topn_structure_movers_hard_cap"] == 7
    assert notify_call[2]["topn_structure_tier_max_names"] == 8

    last = [c for c in factory.rec.calls if c[0] == "write_last"][0]
    assert last[1][2] is None
