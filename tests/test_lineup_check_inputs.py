"""The Lineup check's setting and its tip-off source (docs/lineup-check.md)."""

from datetime import UTC, date, datetime

import pytest

from nba_sheet import config as app_config
from nba_sheet.services.slate_window import ScheduleUnavailable, resolve_day_tipoffs

NOW = datetime(2026, 12, 13, 2, 0, tzinfo=UTC)  # 9 PM Eastern on the 12th
_CONFIG = {"spreadsheet_id": "sheet", "discord_webhook": "hook", "fetch_flabs_data": False} | {
    "etr_username": "user",
    "etr_password": "password",
}


@pytest.mark.parametrize(
    ("in_file", "in_env", "expected"),
    [({}, None, True), ({"lineup_check_notification_enabled": False}, None, False), ({}, "false", False)],
    ids=["default", "config file", "environment"],
)
@pytest.mark.usefixtures("frozen_now")
def test_the_lineup_check_setting(monkeypatch, in_file, in_env, expected):
    monkeypatch.setattr(app_config.common_config, "load_json_config", lambda _path: _CONFIG | in_file)
    if in_env is None:
        monkeypatch.delenv("LINEUP_CHECK_NOTIFICATION_ENABLED", raising=False)
    else:
        monkeypatch.setenv("LINEUP_CHECK_NOTIFICATION_ENABLED", in_env)

    settings = app_config.notification_settings(app_config.load_config())

    assert settings.lineup_check_notification_enabled is expected


def test_day_tipoffs_are_those_of_the_eastern_date_from_the_cache_before_the_schedule_service():
    tip = {"AAA": NOW}
    asked: list[date] = []

    def cache(day: date):
        asked.append(day)
        return tip

    assert resolve_day_tipoffs(NOW, cache, lambda _day: pytest.fail("the cache has the day")) == tip
    assert asked == [date(2026, 12, 12)]


def test_a_day_with_no_games_has_no_tipoffs():
    assert resolve_day_tipoffs(NOW, lambda _day: {}, lambda _day: {}) == {}


def test_a_schedule_that_cannot_be_read_is_not_a_day_with_no_games():
    def down(_day: date):
        raise OSError("schedule down")

    with pytest.raises(ScheduleUnavailable):
        resolve_day_tipoffs(NOW, lambda _day: {}, down)
