"""run_pipeline hands the notification run this run's data, settings and collaborators."""

from dataclasses import replace

from nba_sheet.pipeline import run_pipeline
from tests.pipeline_helpers import DepsFactory


def test_pipeline_passes_card_settings_to_notifications():
    factory = DepsFactory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="last.json")

    settings = next(c for c in factory.rec.calls if c[0] == "notify")[2]["settings"]
    assert (settings.discord_components_v2, settings.spreadsheet_id) == (True, "sheet-id")


def test_pipeline_passes_etr_and_fl_projection_tables_to_notifications():
    factory = DepsFactory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="last.json")

    notify_call = next(c for c in factory.rec.calls if c[0] == "notify")
    assert notify_call[2]["etr_dict"] is factory.etr_data
    assert notify_call[2]["flabs_dict"] is factory.flabs_all
    assert notify_call[2]["combined_all_dict"] is factory.combined_all


def test_pipeline_passes_empty_fl_projection_table_to_notifications_without_flabs_data():
    factory = DepsFactory()

    def fetch_flabs(*_args, **_kwargs):
        return ({}, None)

    deps = factory.deps()._replace(fetch_flabs_data=fetch_flabs)

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    notify_call = next(c for c in factory.rec.calls if c[0] == "notify")
    assert notify_call[2]["flabs_dict"] == {}


def test_pipeline_passes_notification_state_store_and_clock_to_notifications():
    factory = DepsFactory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="last.json")

    passed = next(c for c in factory.rec.calls if c[0] == "notify")[2]
    assert (passed["state_store"], passed["topn_state_store"], passed["now"]) == (
        factory.state_store,
        factory.topn_state_store,
        factory.clock(),
    )


def test_pipeline_notifications_flag_passes_through():
    factory = DepsFactory(send_notifications=False)
    deps = factory.deps()

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    notify_call = next(c for c in factory.rec.calls if c[0] == "notify")
    assert notify_call[2]["settings"].send_notifications is False
    assert notify_call[1][7] == "etr_dt"
    assert notify_call[1][8] == "flabs_dt"
    assert notify_call[1][9] == "available"
    assert notify_call[2]["etr_topn_analysis"] is factory.etr_topn_analysis


def test_pipeline_passes_disabled_flabs_state_to_notifications_and_persistence():
    factory = DepsFactory()

    def setup(force_update):
        data = factory.deps().setup_services_and_config(force_update)
        return replace(data, services=replace(data.services, flabs_disabled=True))

    def fetch_flabs(*_args, **_kwargs):
        factory.rec.record("fetch_flabs", *_args)
        return ({}, None)

    deps = factory.deps()._replace(
        setup_services_and_config=setup,
        fetch_flabs_data=fetch_flabs,
    )

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    notify_call = next(c for c in factory.rec.calls if c[0] == "notify")
    assert notify_call[1][8] is None
    assert notify_call[1][9] == "disabled"
    assert notify_call[2]["etr_topn_analysis"] is factory.etr_topn_analysis

    last = next(c for c in factory.rec.calls if c[0] == "write_last")
    assert last[1][2] is None
