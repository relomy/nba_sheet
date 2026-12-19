from unittest.mock import Mock

from nba_sheet.pipeline import run_pipeline
from tests.pipeline_helpers import DepsFactory


def test_pipeline_writes_nba_before_nfl_and_nfl_error_does_not_fail_run():
    f = DepsFactory()

    def boom(*_args):
        f.rec.record("nfl")
        raise RuntimeError("nfl exploded")

    run_pipeline(f.deps(write_nfl_projections=boom), force_update=True, last_updated_file="x.json")

    names = f.rec.names()
    assert names.index("nfl") > names.index("write_etr")
    assert names.index("nfl") > names.index("write_last")


def test_pipeline_runs_nfl_when_nba_has_no_updates():
    f = DepsFactory()
    nfl = Mock()
    deps = f.deps(write_nfl_projections=nfl)
    check = deps.check_update_conditions

    def unchanged(*args):
        return False, check(*args)[1]

    run_pipeline(deps._replace(check_update_conditions=unchanged), force_update=False, last_updated_file="x.json")

    nfl.assert_called_once()
    assert "write_etr" not in f.rec.names()


def test_pipeline_logs_nfl_failure_without_naming_a_step(caplog):
    f = DepsFactory()

    def boom(*_args):
        raise ValueError("Missing NFL Main projection rows")

    run_pipeline(f.deps(write_nfl_projections=boom), force_update=True, last_updated_file="x.json")

    [record] = [r for r in caplog.records if r.name == "nba_sheet.pipeline" and "NFL" in r.getMessage()]
    assert record.getMessage() == "ETR NFL fetch failed"
    assert record.exc_info is not None
