"""Central config defaults and environment overrides for nba_sheet."""

from __future__ import annotations

import os
from pathlib import Path

from nba_sheet.paths import repo_file


def _path_from_env(var_name: str, default: Path) -> Path:
    raw = os.getenv(var_name)
    if not raw:
        return default
    path = Path(raw)
    if path.is_absolute():
        return path
    return repo_file(raw)


def config_json_path() -> Path:
    return _path_from_env("NBA_SHEET_CONFIG_FILE", repo_file("config.json"))


def last_updated_path() -> Path:
    return _path_from_env("NBA_SHEET_LAST_UPDATED_FILE", repo_file("last_updated.json"))


def logs_dir_path() -> Path:
    return _path_from_env("NBA_SHEET_LOG_DIR", repo_file("logs"))


def service_account_path() -> Path:
    return _path_from_env("NBA_SHEET_SERVICE_ACCOUNT_FILE", repo_file("client_secret.json"))


def name_shortcuts_path() -> Path:
    return _path_from_env("NBA_SHEET_NAME_SHORTCUTS_FILE", repo_file("name_shortcuts.json"))

