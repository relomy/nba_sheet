"""Central config defaults, file paths, and environment overrides for nba_sheet."""

from __future__ import annotations

import os
from pathlib import Path

from dfs_common import config as common_config

from nba_sheet.paths import repo_file
from nba_sheet.services.types import Config


def _parse_non_negative_float(setting_name: str):
    def parser(value: object) -> float:
        try:
            parsed = float(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"{setting_name} must be a valid number") from exc
        if parsed < 0:
            raise RuntimeError(f"{setting_name} must be non-negative")
        return parsed

    return parser


def _bounded_int_parser(setting_name: str, minimum: int, maximum: int | None = None):
    def parser(value: object) -> int:
        try:
            parsed = int(str(value).strip())
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"{setting_name} must be a valid integer") from exc
        if parsed < minimum:
            raise RuntimeError(f"{setting_name} must be at least {minimum}")
        if maximum is not None and parsed > maximum:
            raise RuntimeError(f"{setting_name} must be at most {maximum}")
        return parsed

    return parser


def _resolve_lineup_notification_delta_threshold(config_data: dict[str, object]) -> float:
    return common_config.resolve_setting(
        name="lineup_notification_delta_threshold",
        env_name="LINEUP_NOTIFICATION_DELTA_THRESHOLD",
        config=config_data,
        default=0.0,
        parser=_parse_non_negative_float("lineup_notification_delta_threshold"),
    )


def _resolve_top_lineups_count(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="top_lineups_count",
        env_name="TOP_LINEUPS_COUNT",
        config=config_data,
        default=5,
        parser=_bounded_int_parser("top_lineups_count", 1),
    )


def _resolve_must_have_min_appearances(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="must_have_min_appearances",
        env_name="MUST_HAVE_MIN_APPEARANCES",
        config=config_data,
        default=4,
        parser=_bounded_int_parser("must_have_min_appearances", 1),
    )


def _resolve_min_lineup_diff(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="min_lineup_diff",
        env_name="MIN_LINEUP_DIFF",
        config=config_data,
        default=2,
        parser=_bounded_int_parser("min_lineup_diff", 1, 7),
    )


def _resolve_topn_structure_notification_enabled(config_data: dict[str, object]) -> bool:
    return common_config.resolve_setting(
        name="topn_structure_notification_enabled",
        env_name="TOPN_STRUCTURE_NOTIFICATION_ENABLED",
        config=config_data,
        default=True,
        parser=common_config.parse_bool,
    )


def _resolve_discord_components_v2(config_data: dict[str, object]) -> bool:
    return common_config.resolve_setting(
        name="discord_components_v2",
        env_name="DISCORD_COMPONENTS_V2",
        config=config_data,
        default=True,
        parser=common_config.parse_bool,
    )


def _resolve_topn_structure_notification_cooldown_minutes(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="topn_structure_notification_cooldown_minutes",
        env_name="TOPN_STRUCTURE_NOTIFICATION_COOLDOWN_MINUTES",
        config=config_data,
        default=15,
        parser=_bounded_int_parser("topn_structure_notification_cooldown_minutes", 0),
    )


def _resolve_topn_structure_exposure_move_threshold(config_data: dict[str, object]) -> float:
    return common_config.resolve_setting(
        name="topn_structure_exposure_move_threshold",
        env_name="TOPN_STRUCTURE_EXPOSURE_MOVE_THRESHOLD",
        config=config_data,
        default=20.0,
        parser=_parse_non_negative_float("topn_structure_exposure_move_threshold"),
    )


def _resolve_topn_structure_stabilization_runs(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="topn_structure_stabilization_runs",
        env_name="TOPN_STRUCTURE_STABILIZATION_RUNS",
        config=config_data,
        default=2,
        parser=_bounded_int_parser("topn_structure_stabilization_runs", 1),
    )


def _resolve_topn_structure_movers_count(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="topn_structure_movers_count",
        env_name="TOPN_STRUCTURE_MOVERS_COUNT",
        config=config_data,
        default=5,
        parser=_bounded_int_parser("topn_structure_movers_count", 1),
    )


def _resolve_topn_structure_movers_hard_cap(config_data: dict[str, object], movers_count: int) -> int:
    return common_config.resolve_setting(
        name="topn_structure_movers_hard_cap",
        env_name="TOPN_STRUCTURE_MOVERS_HARD_CAP",
        config=config_data,
        default=7,
        parser=_bounded_int_parser("topn_structure_movers_hard_cap", movers_count),
    )


def _resolve_topn_structure_tier_max_names(config_data: dict[str, object]) -> int:
    return common_config.resolve_setting(
        name="topn_structure_tier_max_names",
        env_name="TOPN_STRUCTURE_TIER_MAX_NAMES",
        config=config_data,
        default=8,
        parser=_bounded_int_parser("topn_structure_tier_max_names", 1),
    )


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


def browser_snapshot_path() -> Path:
    return _path_from_env("NBA_SHEET_BROWSER_SNAPSHOT_FILE", repo_file("browser_snapshot.json"))


def logs_dir_path() -> Path:
    return _path_from_env("NBA_SHEET_LOG_DIR", repo_file("logs"))


def service_account_path() -> Path:
    return _path_from_env("NBA_SHEET_SERVICE_ACCOUNT_FILE", repo_file("client_secret.json"))


def name_shortcuts_path() -> Path:
    return _path_from_env("NBA_SHEET_NAME_SHORTCUTS_FILE", repo_file("name_shortcuts.json"))


def alias_file_path() -> Path:
    return _path_from_env("NBA_SHEET_ALIAS_FILE", repo_file("player_aliases.json"))


def unmatched_players_path() -> Path:
    return _path_from_env("NBA_SHEET_UNMATCHED_FILE", repo_file("unmatched_players.json"))


def optimized_lineups_path() -> Path:
    return _path_from_env("NBA_SHEET_LINEUPS_FILE", repo_file("optimized_lineups.json"))


def topn_notification_state_path() -> Path:
    return _path_from_env("NBA_SHEET_TOPN_NOTIFICATION_STATE_FILE", repo_file("topn_notification_state.json"))


def etr_player_data_path() -> Path:
    return _path_from_env("NBA_SHEET_ETR_DATA_FILE", repo_file("etr_player_data.json"))


def flabs_csv_cache_path() -> Path:
    return _path_from_env("NBA_SHEET_FLABS_CSV_CACHE_FILE", repo_file("flabs_projections.csv"))


def schedule_cache_dir_path() -> Path:
    return _path_from_env("NBA_SHEET_SCHEDULE_CACHE_DIR", repo_file("sources", "schedule_cache"))


def etr_cookie_path() -> Path:
    return _path_from_env("NBA_SHEET_ETR_COOKIE_FILE", repo_file("cookies_etr.pkl"))


def flabs_cookie_path() -> Path:
    return _path_from_env("NBA_SHEET_FLABS_COOKIE_FILE", repo_file("cookies_flabs.pkl"))


def load_config() -> Config:
    config_data = common_config.load_json_config(str(config_json_path()))
    merged: Config = dict(config_data)
    merged["lineup_notification_delta_threshold"] = _resolve_lineup_notification_delta_threshold(config_data)
    merged["top_lineups_count"] = _resolve_top_lineups_count(config_data)
    merged["must_have_min_appearances"] = _resolve_must_have_min_appearances(config_data)
    merged["min_lineup_diff"] = _resolve_min_lineup_diff(config_data)
    merged["discord_components_v2"] = _resolve_discord_components_v2(config_data)
    merged["topn_structure_notification_enabled"] = _resolve_topn_structure_notification_enabled(config_data)
    merged["topn_structure_notification_cooldown_minutes"] = _resolve_topn_structure_notification_cooldown_minutes(
        config_data
    )
    merged["topn_structure_exposure_move_threshold"] = _resolve_topn_structure_exposure_move_threshold(config_data)
    merged["topn_structure_stabilization_runs"] = _resolve_topn_structure_stabilization_runs(config_data)
    merged["topn_structure_movers_count"] = _resolve_topn_structure_movers_count(config_data)
    merged["topn_structure_movers_hard_cap"] = _resolve_topn_structure_movers_hard_cap(
        config_data, merged["topn_structure_movers_count"]
    )
    merged["topn_structure_tier_max_names"] = _resolve_topn_structure_tier_max_names(config_data)
    fetch_flabs_data = common_config.resolve_setting(
        name="fetch_flabs_data",
        env_name="FETCH_FLABS_DATA",
        config=config_data,
        default=True,
        parser=common_config.parse_bool,
    )
    merged["fetch_flabs_data"] = fetch_flabs_data

    if fetch_flabs_data:
        settings = common_config.resolve_nba_sheet_settings(config_data)
        merged["etr_username"] = settings.etr_username
        merged["etr_password"] = settings.etr_password
        merged["flabs_username"] = settings.flabs_username
        merged["flabs_password"] = settings.flabs_password
        merged["spreadsheet_id"] = settings.spreadsheet_id
        merged["discord_webhook"] = settings.discord_webhook
        merged["send_notifications"] = settings.send_notifications
        return merged

    merged["etr_username"] = common_config.resolve_setting(
        name="etr_username",
        env_name="ETR_USERNAME",
        config=config_data,
        required=True,
    )
    merged["etr_password"] = common_config.resolve_setting(
        name="etr_password",
        env_name="ETR_PASSWORD",
        config=config_data,
        required=True,
    )
    merged["spreadsheet_id"] = common_config.resolve_setting(
        name="spreadsheet_id",
        env_name="SPREADSHEET_ID",
        config=config_data,
        required=True,
    )
    merged["discord_webhook"] = common_config.resolve_setting(
        name="discord_webhook",
        env_name="DISCORD_WEBHOOK",
        config=config_data,
        required=True,
    )
    merged["send_notifications"] = common_config.resolve_setting(
        name="send_notifications",
        env_name="SEND_NOTIFICATIONS",
        config=config_data,
        default=True,
        parser=common_config.parse_bool,
    )
    return merged
