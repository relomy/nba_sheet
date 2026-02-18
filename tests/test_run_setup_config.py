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
