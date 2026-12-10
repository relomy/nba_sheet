from dataclasses import replace
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from nba_sheet.pipeline import run_pipeline
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.projections_pipeline import write_etr_sheet
from nba_sheet.services.types import ProjectionTable
from tests.lineup_notification_helpers import RecordingSender, lineup_entry, opto
from tests.pipeline_helpers import DepsFactory
from tests.typed_fixtures import update_check


def test_pipeline_fetch_etr_failure_stops_pipeline():
    factory = DepsFactory()

    def fetch_etr(*_args, **_kwargs):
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
    factory = DepsFactory()
    factory.sheet = Mock()
    base_setup = factory.deps().setup_services_and_config

    def setup(force):
        data = base_setup(force)
        return replace(data, config=replace(data.config, constraints_changed=constraints_changed))

    deps = factory.deps(
        setup_services_and_config=setup,
        check_update_conditions=lambda _config, _services: (True, update_check(etr_changed=etr_changed)),
        fetch_etr_data=lambda *_args, **_kwargs: (projections, projections, bool(projections), None),
        fetch_flabs_data=lambda *_args, **_kwargs: ({}, None),
        write_etr_sheet=write_etr_sheet,
    )

    run_pipeline(deps, force_update=force_update, last_updated_file="last.json")

    factory.sheet.clear_sheet_range.assert_not_called()
    factory.sheet.write_values_to_sheet_range.assert_not_called()
    factory.sheet.add_last_updated_timestamp.assert_not_called()


def test_write_etr_sheet_updates_when_projections_available():
    sheet = Mock()
    projections: ProjectionTable = {"Player A": {"DK Salary": "8500", "DK Points": 42.5}}

    write_etr_sheet(sheet, projections, etr_changed=True, force_update=False, constraints_changed=False)

    sheet.clear_sheet_range.assert_called_once_with("A3:K999", sheet_name="ETR Projections")
    values = sheet.write_values_to_sheet_range.call_args.args[0]
    assert len(values) == 2
    assert values[1][1] == "Player A"
    assert values[1][3] == 8500
    assert values[1][5] == 42.5
    sheet.add_last_updated_timestamp.assert_called_once_with(sheet_name="ETR Projections", cell="A1")


def test_write_etr_sheet_skips_record_with_missing_salary():
    sheet = Mock()
    projections: ProjectionTable = {
        "A": {"Team": "AAA", "DK Position": "PG", "DK Salary": None, "Minutes": 30.0, "DK Points": 25.5},
        "B": {"Team": "BBB", "DK Position": "SG", "DK Salary": "5,000", "Minutes": 20.0, "DK Points": 10.0},
    }

    write_etr_sheet(sheet, projections, etr_changed=True, force_update=False, constraints_changed=False)

    values = sheet.write_values_to_sheet_range.call_args.args[0]
    assert [row[1] for row in values[1:]] == ["B"]


def test_write_etr_sheet_writes_none_ceiling_own_and_tipoff_as_blank_or_zero():
    sheet = Mock()
    projections: ProjectionTable = {
        "A": {
            "Team": "AAA",
            "DK Position": "PG",
            "DK Salary": "5000",
            "Minutes": 20.0,
            "DK Points": 10.0,
            "DK Ceiling": None,
            "DK Own": None,
            "Game": "AAA@BBB",
            "Tipoff (ET)": None,
        },
    }

    write_etr_sheet(sheet, projections, etr_changed=True, force_update=False, constraints_changed=False)

    values = sheet.write_values_to_sheet_range.call_args.args[0]
    assert values[1] == ["AAA", "A", "PG", 5000, 20.0, 10.0, 2.0, 0.0, 0.0, "AAA@BBB", ""]


def test_pipeline_schedule_failure_stops_pipeline():
    factory = DepsFactory()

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
    factory = DepsFactory()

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
    factory = DepsFactory()
    factory.sheet = Mock()
    factory.bot = RecordingSender(fail_on_calls=(1, 2))  # the card, then its text fallback
    factory.etr_data = {}
    factory.etr_all = {}
    factory.flabs_all = {}
    factory.combined_dict = {}
    factory.combined_all = {}
    factory.etr_updated = factory.flabs_updated = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)

    def optimize(a, b, c, etr_available, config, tips, matchups):
        factory.rec.record("optimize")
        return ({"ETR DK Points": opto("ETR DK Points", [lineup_entry("ETR DK Points", "A", "PG", 50.0)])}, None)

    deps = factory.deps(optimize_lineups=optimize, handle_notifications_and_changes=handle_notifications_and_changes)

    caplog.set_level("ERROR")
    run_pipeline(deps, force_update=False, last_updated_file="last.json")

    assert factory.rec.names()[-2:] == ["final_out", "write_last"]
    assert [r.getMessage() for r in caplog.records if "NOTIFICATION_FAILURE" in r.getMessage()] == [
        "NOTIFICATION_FAILURE notification=ETR DK Points error=send 2 failed"
    ]
