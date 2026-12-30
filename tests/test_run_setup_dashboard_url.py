"""The ``dashboard_url`` setting, from env and ``config.json`` to ``NotificationSettings``."""

import pytest

from nba_sheet import config as app_config


@pytest.mark.parametrize(
    ("file_value", "env_value", "expected"),
    [
        ({}, None, ""),
        ({"dashboard_url": None}, None, ""),
        ({"dashboard_url": "   "}, None, ""),
        ({"dashboard_url": "https://file.example.com/"}, None, "https://file.example.com/"),
        ({"dashboard_url": "https://file.example.com/"}, "", "https://file.example.com/"),
        ({"dashboard_url": "https://file.example.com/"}, "https://env.example.com/", "https://env.example.com/"),
        ({}, "https://env.example.com/", "https://env.example.com/"),
    ],
)
def test_dashboard_url_resolves_env_then_file_then_empty(
    monkeypatch: pytest.MonkeyPatch, file_value: dict, env_value: str | None, expected: str
) -> None:
    base = {
        "etr_username": "u",
        "etr_password": "p",
        "spreadsheet_id": "sheet",
        "discord_webhook": "hook",
        "fetch_flabs_data": False,
        **file_value,
    }
    monkeypatch.setattr(app_config.common_config, "load_json_config", lambda _p: base)
    if env_value is None:
        monkeypatch.delenv("DASHBOARD_URL", raising=False)
    else:
        monkeypatch.setenv("DASHBOARD_URL", env_value)

    assert app_config.notification_settings(app_config.load_config()).dashboard_url == expected
