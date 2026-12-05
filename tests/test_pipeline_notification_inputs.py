"""run_pipeline hands the notification run this run's data, settings and collaborators."""

from nba_sheet.pipeline import run_pipeline
from tests.pipeline_helpers import _DepsFactory


def test_pipeline_passes_card_settings_to_notifications():
    factory = _DepsFactory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="last.json")

    notify_call = [c for c in factory.rec.calls if c[0] == "notify"][0]
    assert notify_call[2]["discord_components_v2"] is True
    assert notify_call[2]["spreadsheet_id"] == "sheet-id"


def test_pipeline_passes_etr_and_fl_projection_tables_to_notifications():
    factory = _DepsFactory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="last.json")

    notify_call = [c for c in factory.rec.calls if c[0] == "notify"][0]
    assert notify_call[2]["etr_dict"] is factory.etr_data
    assert notify_call[2]["flabs_dict"] is factory.flabs_all
    assert notify_call[2]["combined_all_dict"] is factory.combined_all


def test_pipeline_passes_empty_fl_projection_table_to_notifications_without_flabs_data():
    factory = _DepsFactory()

    def fetch_flabs(_data):
        return ({}, None)

    deps = factory.deps()._replace(fetch_flabs_data=fetch_flabs)

    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    notify_call = [c for c in factory.rec.calls if c[0] == "notify"][0]
    assert notify_call[2]["flabs_dict"] == {}


def test_pipeline_passes_notification_state_store_and_clock_to_notifications():
    factory = _DepsFactory()

    run_pipeline(factory.deps(), force_update=False, last_updated_file="last.json")

    passed = [c for c in factory.rec.calls if c[0] == "notify"][0][2]
    assert (passed["state_store"], passed["topn_state_store"], passed["clock"]) == (
        factory.state_store,
        factory.topn_state_store,
        factory.clock,
    )
