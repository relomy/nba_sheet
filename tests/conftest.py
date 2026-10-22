"""Shared pytest fixtures."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from nba_sheet.services import lineup_notification_rendering as rendering


@pytest.fixture(autouse=True)
def _isolate_name_shortcuts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Point name shortcuts at a missing file so a developer's local one never leaks into tests."""
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(tmp_path / "no_name_shortcuts.json"))
    rendering._load_name_shortcuts.cache_clear()
    yield
    rendering._load_name_shortcuts.cache_clear()
