"""Regression tests for shared test setup."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests import conftest


def test_shared_setup_does_not_import_rendering() -> None:
    setup = Path(conftest.__file__)
    script = """
import builtins
import runpy
import sys

original_import = builtins.__import__
def guarded_import(name, *args, **kwargs):
    if name == "dfs_common" or name.startswith("dfs_common."):
        raise ImportError("private dependency is unavailable")
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded_import
runpy.run_path(sys.argv[1])
assert "nba_sheet.services.lineup_notification_rendering" not in sys.modules
"""
    subprocess.run([sys.executable, "-c", script, str(setup)], check=True)


@pytest.mark.parametrize("preloaded", [False, True])
def test_name_shortcuts_cache_is_cleared_at_test_boundaries(tmp_path, monkeypatch, preloaded) -> None:
    name = "nba_sheet.services.lineup_notification_rendering"
    monkeypatch.delitem(sys.modules, name, raising=False)
    clear = Mock()
    rendering = SimpleNamespace(_load_name_shortcuts=SimpleNamespace(cache_clear=clear))
    if preloaded:
        monkeypatch.setitem(sys.modules, name, rendering)

    fixture = getattr(conftest._isolate_name_shortcuts, "__wrapped__")(tmp_path, monkeypatch)
    next(fixture)
    assert clear.call_count == int(preloaded)
    assert Path(os.environ["NBA_SHEET_NAME_SHORTCUTS_FILE"]) == (tmp_path / "no_name_shortcuts.json")
    if not preloaded:
        monkeypatch.setitem(sys.modules, name, rendering)
    with pytest.raises(StopIteration):
        next(fixture)
    assert clear.call_count == 1 + int(preloaded)
