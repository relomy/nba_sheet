"""Shared pytest fixtures."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest

from tests import clock_lock

clock_lock.install()


def _clear_loaded_name_shortcuts() -> None:
    # Look the module up instead of importing it: it imports dfs-common, which
    # the optimizer-drift CI job does not install.
    rendering = sys.modules.get("nba_sheet.services.lineup_notification_rendering")
    if rendering is not None:
        rendering._load_name_shortcuts.cache_clear()


@pytest.fixture(autouse=True)
def _isolate_name_shortcuts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Point name shortcuts at a missing file so a developer's local one never leaks into tests."""
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(tmp_path / "no_name_shortcuts.json"))
    _clear_loaded_name_shortcuts()
    yield
    _clear_loaded_name_shortcuts()


@pytest.fixture(autouse=True)
def _no_schedule_lookup_for_etr_timing(monkeypatch: pytest.MonkeyPatch) -> None:
    """ETR timing must not read the schedule cache or call the NBA schedule service in tests."""
    from nba_sheet.services.slate_window import no_slate_window

    for module_name in ("nba_sheet.services.run_setup", "nba_sheet.cli.check_etr"):
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError:
            # These modules import dfs-common, which the optimizer-drift CI job does not
            # install. A module that cannot be imported cannot be used, so it needs no stub.
            continue
        monkeypatch.setattr(module, "production_slate_window", no_slate_window)


@pytest.fixture(autouse=True)
def _isolate_etr_cooldown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test's ETR cooldown state out of the repo root, where it would leak between runs."""
    monkeypatch.setenv("NBA_SHEET_ETR_COOLDOWN_FILE", str(tmp_path / "etr_cooldown.json"))
    monkeypatch.setenv("NBA_SHEET_ETR_SIGN_INS_FILE", str(tmp_path / "etr_sign_ins.json"))
    monkeypatch.setenv("NBA_SHEET_ETR_STATUS_FILE", str(tmp_path / "etr_status.json"))
    try:
        browser_login = importlib.import_module("nba_sheet.services.implementations.etr.browser_login")
    except ModuleNotFoundError:  # the optimizer-drift CI job does not install playwright's dependants
        return
    monkeypatch.setattr(browser_login, "_now", lambda: clock_lock.FIXED_NOW)


@pytest.fixture(autouse=True)
def _isolate_nfl_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the NFL saved and dashboard files out of the repo root."""
    for source in ("MAIN", "MINI", "SHOWDOWN"):
        monkeypatch.setenv(f"NBA_SHEET_NFL_{source}_SAVED_FILE", str(tmp_path / f"nfl_{source}_saved.json"))
        monkeypatch.setenv(f"NBA_SHEET_NFL_{source}_FILE", str(tmp_path / f"nfl_{source}.json"))


@pytest.fixture(autouse=True)
def _isolate_success_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests from writing the checkout's success marker, which a health check reads."""
    monkeypatch.setenv("NBA_SHEET_LAST_SUCCESS_FILE", str(tmp_path / "main.last-success"))


@pytest.fixture
def frozen_now() -> Iterator[datetime]:
    """Run the test with the clock fixed at ``clock_lock.FIXED_NOW``, which it yields."""
    with clock_lock.fixed_clock(clock_lock.FIXED_NOW):
        yield clock_lock.FIXED_NOW


@pytest.fixture
def nfl_state(tmp_path: Path):
    from nba_sheet.services import etr_nfl

    return etr_nfl.NflState(tmp_path / "etr.json", str(tmp_path / "etr.lock"))


# Runtime paths the autouse fixtures above leave at their repo-root defaults.
_LIVE_PATH_VARIABLES = (
    "ALIAS_FILE",
    "BROWSER_SNAPSHOT_FILE",
    "CONFIG_FILE",
    "ETR_COOKIE_FILE",
    "ETR_DATA_FILE",
    "FLABS_COOKIE_FILE",
    "FLABS_CSV_CACHE_FILE",
    "LAST_UPDATED_FILE",
    "LINEUPS_FILE",
    "LOG_DIR",
    "NFL_SCHEDULE_FILE",
    "PROJECTION_HISTORY_DIR",
    "RUN_RESULTS_FILE",
    "SCHEDULE_CACHE_DIR",
    "SERVICE_ACCOUNT_FILE",
    "TOPN_NOTIFICATION_STATE_FILE",
    "UNMATCHED_FILE",
    "UPLOAD_LOCK_DIR",
)


@pytest.fixture
def hermetic_entry_point(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    """Keep a developer's .env, log handlers and runtime files out of the snapshot uploader entry point."""
    from nba_sheet.cli import snapshot_upload
    from tests.snapshot_upload_helpers import SETTINGS

    monkeypatch.setattr(snapshot_upload, "load_dotenv", lambda: None)
    monkeypatch.setattr(snapshot_upload, "configure_logging", lambda: None)
    for variable in _LIVE_PATH_VARIABLES:
        monkeypatch.setenv(f"NBA_SHEET_{variable}", str(tmp_path / "unset" / variable.lower()))
    for name, value in SETTINGS.items():
        monkeypatch.setenv(name, value)
    with clock_lock.fixed_clock(clock_lock.FIXED_NOW):
        yield
