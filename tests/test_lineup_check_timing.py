"""When the Lineup check sends, retries and stays quiet (docs/lineup-check.md)."""

import json
from datetime import timedelta

import pytest

from nba_sheet.services.metrics import ETR
from tests.lineup_check_helpers import LINEUP, TWO_SWAPS, Slate, at
from tests.lineup_notification_helpers import RecordingSender


@pytest.fixture
def slate(tmp_path):
    return Slate(tmp_path)


@pytest.mark.parametrize(
    ("now", "sends"),
    [(at(18, 44), 0), (at(18, 45), 1), (at(18, 59), 1), (at(19), 0), (at(19, 20), 0)],
    ids=["too early", "15 min before", "last minute", "at tip-off", "after"],
)
def test_the_check_goes_out_only_in_the_15_minutes_before_the_slates_first_game(slate, now, sends):
    slate.morning_then(now)

    slate.saved_run()

    assert len(slate.check_messages()) == sends


def test_one_check_per_slate(slate):
    slate.morning_then(at(18, 46))

    slate.saved_run()
    slate.clock.now = at(18, 51)
    slate.saved_run()
    slate.full_run()

    assert len(slate.check_messages()) == 1


@pytest.mark.parametrize("tipoffs", [{}, None, {"ZZZ": at(19)}], ids=["no games", "unknown schedule", "other teams"])
def test_no_check_without_a_first_game(slate, tipoffs):
    slate.morning_then(at(18, 50))
    slate.tipoffs = tipoffs

    slate.saved_run()

    assert slate.bot.messages == []


@pytest.mark.parametrize(
    "settings",
    [
        {"lineup_check_notification_enabled": False},
        {"send_notifications": False},
        {"notify_lineups": {ETR.key: False}},
    ],
    ids=["this message off", "notifications off", "ETR off"],
)
def test_settings_turn_the_check_off(slate, settings):
    slate.settings = settings
    slate.morning_then(at(18, 50))

    slate.saved_run()

    assert slate.bot.messages == []


def test_with_the_check_off_the_alert_still_goes_out(slate):
    slate.settings = {"lineup_check_notification_enabled": False}
    slate.morning_then(at(18, 50))

    slate.full_run(TWO_SWAPS)

    assert slate.check_messages() == []
    assert len(slate.bot.messages) == 1


def test_a_failed_check_is_retried_by_the_next_run(slate):
    slate.morning_then(at(18, 46))
    slate.bot = RecordingSender(fail_on_calls=(1,))

    slate.saved_run()
    slate.clock.now = at(18, 51)
    slate.saved_run()

    assert len(slate.bot.failed_messages) == 1
    assert len(slate.check_messages()) == 1


def test_a_failed_swaps_check_is_retried_with_the_same_swaps_and_then_moves_the_baseline(slate):
    slate.morning_then(at(18, 46))
    slate.bot = RecordingSender(fail_on_calls=(1,))

    slate.full_run(TWO_SWAPS)
    assert slate.names_in("last_notified_lineup") == list(LINEUP)
    # Only the snapshot is kept for the retry: the baseline is the last posted lineup, already saved.
    assert list(slate.etr_state()["lineup_check"]["unsent_projections"]["Ivy Ilex"]) == ["points", "minutes"]
    slate.clock.now = at(18, 51)
    slate.saved_run()

    assert slate.bot.messages == slate.bot.failed_messages
    assert slate.names_in("last_notified_lineup") == list(TWO_SWAPS)
    assert slate.etr_state()["last_notified_projections"]["Ivy Ilex"]["points"] == 29.6
    assert slate.etr_state()["undelivered"] is False


def test_a_full_run_retries_a_failed_swaps_check_in_place_of_the_alert(slate):
    slate.morning_then(at(18, 46))
    slate.bot = RecordingSender(fail_on_calls=(1,))

    slate.full_run(TWO_SWAPS)
    slate.clock.now = at(18, 51)
    slate.full_run(TWO_SWAPS)

    assert len(slate.bot.messages) == 1
    assert slate.bot.messages[0].startswith("**🔄 Lineup check: 2 swaps just now**")


def test_a_failed_check_is_dropped_at_tip_off_and_the_alert_still_reports_the_change(slate):
    slate.morning_then(at(18, 56))
    slate.bot = RecordingSender(fail_on_calls=(1,))

    slate.full_run(TWO_SWAPS)
    slate.clock.now = at(19, 1)
    slate.saved_run()
    assert slate.bot.messages == []

    slate.full_run(TWO_SWAPS)
    assert slate.check_messages() == []
    assert len(slate.bot.messages) == 1


def test_the_days_first_lineup_is_announced_by_the_alert_and_checked_by_the_next_run(slate):
    slate.clock.now = at(18, 46) - timedelta(days=1)
    slate.full_run(TWO_SWAPS)
    slate.bot.messages.clear()
    slate.clock.now = at(18, 46)

    slate.full_run()
    assert slate.check_messages() == []
    assert len(slate.bot.messages) == 1

    slate.saved_run()
    assert len(slate.check_messages()) == 1


def test_yesterdays_lineup_is_not_checked(slate):
    slate.clock.now = at(16) - timedelta(days=1)
    slate.full_run()
    slate.bot.messages.clear()
    slate.clock.now = at(18, 50)

    slate.saved_run()

    assert slate.bot.messages == []


def test_a_state_file_from_before_the_check_loads_and_claims_no_time(slate):
    lineup = {"Lineup": [{"Name": name, "Position": "PG"} for name in LINEUP], f"Total {ETR.key}": 254.3}
    old = {ETR.key: {"current_lineup": lineup, "last_notified_lineup": lineup}}
    slate.store.path.write_text(json.dumps(old))
    slate.clock.now = at(18, 50)

    slate.saved_run()
    assert slate.bot.messages == []

    slate.full_run()
    assert slate.bot.messages[0].startswith("**✅ Lineup check: no changes**\n")
