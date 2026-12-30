"""A run asks for an upload when it has something new to show, and nothing about the request can change the run."""

from nba_sheet.pipeline import run_pipeline
from tests.pipeline_helpers import DepsFactory


def _run(factory: DepsFactory, **overrides):
    rec = factory.rec
    fakes = {
        "write_nfl_projections": lambda *_a: rec.record("nfl"),
        "report_nfl_status": lambda *_a: rec.record("nfl_status"),
        "save_run_results": lambda *_a: rec.record("save_results"),
        "request_upload": lambda: rec.record("request_upload"),
    }
    allow_updates = overrides.pop("allow_updates", True)
    deps = factory.deps(allow_updates, **{**fakes, **overrides})
    run_pipeline(deps, force_update=False, last_updated_file="last.json")
    return rec.names()


def _saved_before_each_request(names: list[str]) -> list[list[str]]:
    return [names[:i] for i, name in enumerate(names) if name == "request_upload"]


def test_a_run_with_new_projections_requests_after_the_status_the_results_and_the_nfl_step():
    names = _run(DepsFactory())

    assert names.count("request_upload") == 3
    first, second, third = _saved_before_each_request(names)
    assert first[-1] == "nfl_status" and "fetch_etr" not in first
    assert "save_results" in second and "nfl" not in second
    assert third[-1] == "nfl"
    assert names[-1] == "request_upload"


def test_a_run_with_nothing_to_do_requests_once_after_the_nfl_step():
    names = _run(DepsFactory(), allow_updates=False)

    assert names[-2:] == ["nfl", "request_upload"]
    assert names.count("request_upload") == 1


def test_a_failing_request_is_logged_and_the_run_still_saves_its_results(caplog):
    factory = DepsFactory()

    def explode():
        factory.rec.record("request_upload")
        raise OSError("no fork")

    names = _run(factory, request_upload=explode)

    assert names.count("request_upload") == 3
    assert "save_results" in names and names[-1] == "request_upload"
    assert "UPLOAD_REQUEST_FAILED" in caplog.text
