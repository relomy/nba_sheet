"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_name_shortcuts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Point name shortcuts at a missing file so a developer's local one never leaks into tests."""
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(tmp_path / "no_name_shortcuts.json"))
    rendering = sys.modules.get("nba_sheet.services.lineup_notification_rendering")
    if rendering is not None:
        rendering._load_name_shortcuts.cache_clear()
    yield
    rendering = sys.modules.get("nba_sheet.services.lineup_notification_rendering")
    if rendering is not None:
        rendering._load_name_shortcuts.cache_clear()
