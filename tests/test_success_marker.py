"""The lineup run's success marker: touched only when a run finishes without an error."""

import logging
import os
from pathlib import Path

import pytest

from nba_sheet import config as app_config
from nba_sheet.cli import main as cli_main
from nba_sheet.pipeline import run_pipeline
from tests.clock_lock import FIXED_NOW, fixed_clock
from tests.pipeline_helpers import DepsFactory

OLD = 1_000_000.0


@pytest.fixture
def marker(monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(cli_main, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli_main, "configure_logging", lambda: None)
    return app_config.last_success_path()


def _run_with(monkeypatch: pytest.MonkeyPatch, **deps_options) -> None:
    """``run_cli`` through the real pipeline, with fake dependencies."""
    factory = DepsFactory()
    deps = factory.deps(**deps_options)
    monkeypatch.setattr(cli_main, "run_pipeline", lambda _deps, **kwargs: run_pipeline(deps, **kwargs))
    with fixed_clock(FIXED_NOW):
        cli_main.run_cli([])


def _age(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    os.utime(path, (OLD, OLD))


def test_marker_path_is_under_the_checkout(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("NBA_SHEET_LAST_SUCCESS_FILE")

    path = app_config.last_success_path()

    assert path == Path(__file__).resolve().parents[1] / "logs" / "main.last-success"


def test_a_successful_run_creates_the_marker(marker: Path, monkeypatch: pytest.MonkeyPatch):
    assert not marker.exists()

    _run_with(monkeypatch)

    assert marker.exists()


def test_a_run_with_nothing_to_do_updates_the_marker(marker: Path, monkeypatch: pytest.MonkeyPatch):
    _age(marker)

    _run_with(monkeypatch, allow_updates=False)

    assert marker.stat().st_mtime > OLD


def test_a_run_whose_error_is_caught_leaves_the_marker(marker: Path, monkeypatch: pytest.MonkeyPatch, caplog):
    _age(marker)

    def fail(*_args, **_kwargs):
        raise RuntimeError("sheet down")

    _run_with(monkeypatch, write_final_outputs=fail)

    assert marker.stat().st_mtime == OLD
    assert "Unhandled error in main." in caplog.text


def test_a_marker_that_cannot_be_written_is_logged_and_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog
):
    monkeypatch.setattr(cli_main, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli_main, "configure_logging", lambda: None)
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("")
    monkeypatch.setenv("NBA_SHEET_LAST_SUCCESS_FILE", str(blocker / "main.last-success"))

    with caplog.at_level(logging.ERROR):
        _run_with(monkeypatch, allow_updates=False)  # returns normally: the exit code is unchanged

    assert "SUCCESS_MARKER_WRITE_FAILED" in caplog.text
    assert "Unhandled error in main." not in caplog.text
