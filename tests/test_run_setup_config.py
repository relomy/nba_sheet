import pytest

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.notification_settings import NotificationSettings, TopNNotificationSettings

pytestmark = pytest.mark.usefixtures("frozen_now")


def test_load_config_uses_env_overrides(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "flabs_username": "cfg_flabs_u",
        "flabs_password": "cfg_flabs_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("SPREADSHEET_ID", "env_sheet")
    monkeypatch.setenv("SEND_NOTIFICATIONS", "0")

    cfg = setup_mod.load_config()

    assert cfg["spreadsheet_id"] == "env_sheet"
    assert cfg["send_notifications"] is False
    assert cfg["etr_username"] == "cfg_etr_u"


def test_load_config_uses_file_values_when_env_missing(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "flabs_username": "cfg_flabs_u",
        "flabs_password": "cfg_flabs_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.delenv("SPREADSHEET_ID", raising=False)
    monkeypatch.delenv("SEND_NOTIFICATIONS", raising=False)

    cfg = setup_mod.load_config()

    assert cfg["spreadsheet_id"] == "cfg_sheet"
    assert cfg["send_notifications"] is True


def test_load_config_defaults_fetch_flabs_data_to_true(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)

    class _Settings:
        etr_username = "cfg_etr_u"
        etr_password = "cfg_etr_p"
        flabs_username = "resolved_flabs_u"
        flabs_password = "resolved_flabs_p"
        spreadsheet_id = "cfg_sheet"
        discord_webhook = "cfg_hook"
        send_notifications = True

    monkeypatch.setattr(setup_mod.app_config.common_config, "resolve_nba_sheet_settings", lambda _cfg: _Settings())

    cfg = setup_mod.load_config()

    assert cfg["fetch_flabs_data"] is True


def test_load_config_skips_flabs_resolution_when_disabled(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)

    def fail_if_called(_cfg):
        raise AssertionError("resolve_nba_sheet_settings should not be used when FLabs is disabled")

    monkeypatch.setattr(setup_mod.app_config.common_config, "resolve_nba_sheet_settings", fail_if_called)

    cfg = setup_mod.load_config()

    assert cfg["fetch_flabs_data"] is False
    assert cfg["spreadsheet_id"] == "cfg_sheet"


def test_load_config_preserves_non_flabs_env_overrides_when_disabled(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("SPREADSHEET_ID", "env_sheet")
    monkeypatch.setenv("SEND_NOTIFICATIONS", "0")

    def fail_if_called(_cfg):
        raise AssertionError("resolve_nba_sheet_settings should not be used when FLabs is disabled")

    monkeypatch.setattr(setup_mod.app_config.common_config, "resolve_nba_sheet_settings", fail_if_called)

    cfg = setup_mod.load_config()

    assert cfg["spreadsheet_id"] == "env_sheet"
    assert cfg["send_notifications"] is False
    assert cfg["etr_username"] == "cfg_etr_u"


def test_load_config_defaults_lineup_notification_delta_threshold(monkeypatch):
    class _Settings:
        etr_username = "etr_u"
        etr_password = "etr_p"
        flabs_username = "flabs_u"
        flabs_password = "flabs_p"
        spreadsheet_id = "sheet"
        discord_webhook = "hook"
        send_notifications = True

    monkeypatch.delenv("LINEUP_NOTIFICATION_DELTA_THRESHOLD", raising=False)
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: {})
    monkeypatch.setattr(setup_mod.app_config.common_config, "resolve_nba_sheet_settings", lambda _cfg: _Settings())

    cfg = setup_mod.load_config()

    assert cfg["lineup_notification_delta_threshold"] == 0.0


def test_load_config_uses_env_threshold_override(monkeypatch):
    base = {"lineup_notification_delta_threshold": 0.5, "fetch_flabs_data": False}
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("LINEUP_NOTIFICATION_DELTA_THRESHOLD", "1.25")
    monkeypatch.setenv("ETR_USERNAME", "etr_u")
    monkeypatch.setenv("ETR_PASSWORD", "etr_p")
    monkeypatch.setenv("SPREADSHEET_ID", "sheet")
    monkeypatch.setenv("DISCORD_WEBHOOK", "hook")

    cfg = setup_mod.load_config()

    assert cfg["lineup_notification_delta_threshold"] == 1.25


def test_load_config_rejects_negative_threshold(monkeypatch):
    monkeypatch.delenv("LINEUP_NOTIFICATION_DELTA_THRESHOLD", raising=False)
    monkeypatch.setattr(
        setup_mod.app_config.common_config,
        "load_json_config",
        lambda _p: {"lineup_notification_delta_threshold": -0.1, "fetch_flabs_data": False},
    )
    monkeypatch.setenv("ETR_USERNAME", "etr_u")
    monkeypatch.setenv("ETR_PASSWORD", "etr_p")
    monkeypatch.setenv("SPREADSHEET_ID", "sheet")
    monkeypatch.setenv("DISCORD_WEBHOOK", "hook")

    with pytest.raises(RuntimeError, match="lineup_notification_delta_threshold"):
        setup_mod.load_config()


def test_load_config_defaults_top_lineup_settings(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.delenv("TOP_LINEUPS_COUNT", raising=False)
    monkeypatch.delenv("MUST_HAVE_MIN_APPEARANCES", raising=False)
    monkeypatch.delenv("MIN_LINEUP_DIFF", raising=False)

    cfg = setup_mod.load_config()

    assert cfg["top_lineups_count"] == 5
    assert cfg["must_have_min_appearances"] == 4
    assert cfg["min_lineup_diff"] == 2


def test_load_config_defaults_topn_structure_notification_settings(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.delenv("TOPN_STRUCTURE_NOTIFICATION_ENABLED", raising=False)
    monkeypatch.delenv("TOPN_STRUCTURE_NOTIFICATION_COOLDOWN_MINUTES", raising=False)
    monkeypatch.delenv("TOPN_STRUCTURE_EXPOSURE_MOVE_THRESHOLD", raising=False)
    monkeypatch.delenv("TOPN_STRUCTURE_STABILIZATION_RUNS", raising=False)

    cfg = setup_mod.load_config()

    assert cfg["topn_structure_notification_enabled"] is True
    assert cfg["topn_structure_notification_cooldown_minutes"] == 15
    assert cfg["topn_structure_exposure_move_threshold"] == 20.0
    assert cfg["topn_structure_stabilization_runs"] == 2


def test_load_config_defaults_topn_structure_format_settings(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.delenv("TOPN_STRUCTURE_MOVERS_COUNT", raising=False)
    monkeypatch.delenv("TOPN_STRUCTURE_MOVERS_HARD_CAP", raising=False)
    monkeypatch.delenv("TOPN_STRUCTURE_TIER_MAX_NAMES", raising=False)

    cfg = setup_mod.load_config()

    assert cfg["topn_structure_movers_count"] == 5
    assert cfg["topn_structure_movers_hard_cap"] == 7
    assert cfg["topn_structure_tier_max_names"] == 8


_V2_BASE = {
    "etr_username": "cfg_etr_u",
    "etr_password": "cfg_etr_p",
    "spreadsheet_id": "cfg_sheet",
    "discord_webhook": "cfg_hook",
    "send_notifications": True,
    "fetch_flabs_data": False,
}


def test_load_config_defaults_discord_components_v2_to_true(monkeypatch):
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: dict(_V2_BASE))
    monkeypatch.delenv("DISCORD_COMPONENTS_V2", raising=False)

    cfg = setup_mod.load_config()

    assert cfg["discord_components_v2"] is True


def test_load_config_uses_file_value_for_discord_components_v2(monkeypatch):
    base = {**_V2_BASE, "discord_components_v2": False}
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.delenv("DISCORD_COMPONENTS_V2", raising=False)

    cfg = setup_mod.load_config()

    assert cfg["discord_components_v2"] is False


def test_load_config_uses_env_override_for_discord_components_v2(monkeypatch):
    base = {**_V2_BASE, "discord_components_v2": True}
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("DISCORD_COMPONENTS_V2", "0")

    cfg = setup_mod.load_config()

    assert cfg["discord_components_v2"] is False


def test_load_config_uses_env_overrides_for_top_lineup_settings(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
        "top_lineups_count": 5,
        "must_have_min_appearances": 4,
        "min_lineup_diff": 2,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("TOP_LINEUPS_COUNT", "7")
    monkeypatch.setenv("MUST_HAVE_MIN_APPEARANCES", "6")
    monkeypatch.setenv("MIN_LINEUP_DIFF", "3")

    cfg = setup_mod.load_config()

    assert cfg["top_lineups_count"] == 7
    assert cfg["must_have_min_appearances"] == 6
    assert cfg["min_lineup_diff"] == 3


def test_load_config_uses_env_overrides_for_topn_structure_notification_settings(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
        "topn_structure_notification_enabled": True,
        "topn_structure_notification_cooldown_minutes": 15,
        "topn_structure_exposure_move_threshold": 20.0,
        "topn_structure_stabilization_runs": 2,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("TOPN_STRUCTURE_NOTIFICATION_ENABLED", "0")
    monkeypatch.setenv("TOPN_STRUCTURE_NOTIFICATION_COOLDOWN_MINUTES", "30")
    monkeypatch.setenv("TOPN_STRUCTURE_EXPOSURE_MOVE_THRESHOLD", "12.5")
    monkeypatch.setenv("TOPN_STRUCTURE_STABILIZATION_RUNS", "4")

    cfg = setup_mod.load_config()

    assert cfg["topn_structure_notification_enabled"] is False
    assert cfg["topn_structure_notification_cooldown_minutes"] == 30
    assert cfg["topn_structure_exposure_move_threshold"] == 12.5
    assert cfg["topn_structure_stabilization_runs"] == 4


def test_load_config_uses_env_overrides_for_topn_structure_format_settings(monkeypatch):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
        "topn_structure_movers_count": 5,
        "topn_structure_movers_hard_cap": 7,
        "topn_structure_tier_max_names": 8,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv("TOPN_STRUCTURE_MOVERS_COUNT", "6")
    monkeypatch.setenv("TOPN_STRUCTURE_MOVERS_HARD_CAP", "9")
    monkeypatch.setenv("TOPN_STRUCTURE_TIER_MAX_NAMES", "10")

    cfg = setup_mod.load_config()

    assert cfg["topn_structure_movers_count"] == 6
    assert cfg["topn_structure_movers_hard_cap"] == 9
    assert cfg["topn_structure_tier_max_names"] == 10


@pytest.mark.parametrize(
    ("env_name", "env_value", "message"),
    [
        ("TOP_LINEUPS_COUNT", "0", "top_lineups_count must be at least 1"),
        ("MUST_HAVE_MIN_APPEARANCES", "0", "must_have_min_appearances must be at least 1"),
        ("MIN_LINEUP_DIFF", "0", "min_lineup_diff must be at least 1"),
        ("MIN_LINEUP_DIFF", "8", "min_lineup_diff must be at most 7"),
    ],
)
def test_load_config_rejects_invalid_top_lineup_settings(monkeypatch, env_name, env_value, message):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(RuntimeError, match=message):
        setup_mod.load_config()


@pytest.mark.parametrize(
    ("env_name", "env_value", "message"),
    [
        (
            "TOPN_STRUCTURE_NOTIFICATION_COOLDOWN_MINUTES",
            "-1",
            "topn_structure_notification_cooldown_minutes must be at least 0",
        ),
        (
            "TOPN_STRUCTURE_EXPOSURE_MOVE_THRESHOLD",
            "-0.1",
            "topn_structure_exposure_move_threshold must be non-negative",
        ),
        (
            "TOPN_STRUCTURE_STABILIZATION_RUNS",
            "0",
            "topn_structure_stabilization_runs must be at least 1",
        ),
    ],
)
def test_load_config_rejects_invalid_topn_structure_notification_settings(monkeypatch, env_name, env_value, message):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(RuntimeError, match=message):
        setup_mod.load_config()


@pytest.mark.parametrize(
    ("env_name", "env_value", "message", "extra_env"),
    [
        ("TOPN_STRUCTURE_MOVERS_COUNT", "0", "topn_structure_movers_count must be at least 1", {}),
        ("TOPN_STRUCTURE_TIER_MAX_NAMES", "0", "topn_structure_tier_max_names must be at least 1", {}),
        (
            "TOPN_STRUCTURE_MOVERS_HARD_CAP",
            "5",
            "topn_structure_movers_hard_cap must be at least 6",
            {"TOPN_STRUCTURE_MOVERS_COUNT": "6"},
        ),
    ],
)
def test_load_config_rejects_invalid_topn_structure_format_settings(
    monkeypatch, env_name, env_value, message, extra_env
):
    base = {
        "etr_username": "cfg_etr_u",
        "etr_password": "cfg_etr_p",
        "spreadsheet_id": "cfg_sheet",
        "discord_webhook": "cfg_hook",
        "send_notifications": True,
        "fetch_flabs_data": False,
    }
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: base)
    for key, value in extra_env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv(env_name, env_value)

    with pytest.raises(RuntimeError, match=message):
        setup_mod.load_config()


@pytest.mark.parametrize(
    "key",
    [
        "lineup_notification_delta_threshold",
        "topn_structure_notification_cooldown_minutes",
        "topn_structure_exposure_move_threshold",
        "topn_structure_stabilization_runs",
        "topn_structure_movers_count",
        "topn_structure_movers_hard_cap",
        "topn_structure_tier_max_names",
    ],
)
def test_load_config_rejects_null_notification_numbers(monkeypatch, key):
    monkeypatch.setattr(setup_mod.app_config.common_config, "load_json_config", lambda _p: {key: None})
    monkeypatch.delenv(key.upper(), raising=False)

    with pytest.raises(RuntimeError, match=f"{key} must not be null"):
        setup_mod.load_config()


def test_setup_services_and_config_includes_top_lineup_settings(monkeypatch):
    monkeypatch.setattr(
        setup_mod,
        "load_config",
        lambda: {
            "etr_username": "etr_u",
            "etr_password": "etr_p",
            "spreadsheet_id": "sheet",
            "discord_webhook": "hook",
            "send_notifications": True,
            "notify_lineups": {},
            "fetch_flabs_data": False,
            "top_lineups_count": 9,
            "must_have_min_appearances": 6,
            "min_lineup_diff": 3,
            "topn_structure_notification_enabled": False,
            "topn_structure_notification_cooldown_minutes": 42,
            "topn_structure_exposure_move_threshold": 7.5,
            "topn_structure_stabilization_runs": 5,
            "topn_structure_movers_count": 6,
            "topn_structure_movers_hard_cap": 9,
            "topn_structure_tier_max_names": 10,
        },
    )

    class _SheetFake:
        def get_required_players(self) -> list[str]:
            return []

        def get_ignored_players(self) -> list[str]:
            return []

    class _EtrServiceFake:
        def __init__(self, username: str, password: str, *, now) -> None:
            self.username = username
            self.password = password

        def login(self) -> None:
            pass

    monkeypatch.setattr(setup_mod, "build_dfs_sheet_service", lambda spreadsheet_id, now: _SheetFake())
    monkeypatch.setattr(setup_mod, "read_last_updated", lambda _path: {})
    monkeypatch.setattr(setup_mod, "WebhookSender", lambda webhook, chunk_messages=True: object())
    monkeypatch.setattr(setup_mod, "EtrService", _EtrServiceFake)

    setup_data = setup_mod.setup_services_and_config(force_update=False)

    assert setup_data.config.top_lineups_count == 9
    assert setup_data.config.must_have_min_appearances == 6
    assert setup_data.config.min_lineup_diff == 3
    assert setup_data.config.notification_settings == NotificationSettings(
        send_notifications=True,
        notify_lineups={},
        spreadsheet_id="sheet",
        topn=TopNNotificationSettings(
            enabled=False,
            cooldown_minutes=42,
            exposure_move_threshold=7.5,
            stabilization_runs=5,
            movers_count=6,
            movers_hard_cap=9,
            tier_max_names=10,
        ),
    )
