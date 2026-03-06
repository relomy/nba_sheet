import pytest

import nba_sheet.services.run_setup as setup_mod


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
