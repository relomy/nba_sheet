"""The Lineup check beside the ETR alert, and when the run gives it nothing to vouch for (docs/lineup-check.md)."""

import logging
from datetime import timedelta

import pytest

from nba_sheet.services.metrics import AVERAGED, ETR
from tests.lineup_check_helpers import LINEUP, TWO_SWAPS, Slate, at
from tests.lineup_notification_helpers import RecordingSender, lineup_entry, opto


@pytest.fixture
def slate(tmp_path):
    return Slate(tmp_path)


def _fail_the_next_send(slate: Slate) -> None:
    slate.bot = RecordingSender(fail_on_calls=(1,))


def test_an_alert_still_owed_from_an_earlier_run_resends_alone_and_the_next_run_checks(slate):
    slate.morning_then(at(17))
    _fail_the_next_send(slate)
    slate.full_run(TWO_SWAPS)
    slate.clock.now = at(18, 50)

    slate.full_run(TWO_SWAPS)
    assert len(slate.bot.messages) == 1
    assert slate.check_messages() == []

    slate.saved_run()
    assert len(slate.check_messages()) == 1
    assert slate.check_messages()[0].startswith("**✅ Lineup check")


def test_an_alert_owed_on_a_change_is_not_reported_as_swaps_against_yesterdays_lineup(slate):
    slate.clock.now = at(17) - timedelta(days=1)
    slate.full_run()
    slate.clock.now = at(18, 46)
    _fail_the_next_send(slate)
    one_swap = (LINEUP[0], "Ivy Ilex", *LINEUP[2:])
    slate.full_run(one_swap)  # today's first lineup: the alert fails, so yesterday's is still the last posted

    slate.full_run(TWO_SWAPS)

    assert slate.check_messages() == []
    assert len(slate.bot.messages) == 1


def test_a_change_with_no_lineup_ever_posted_is_left_to_the_alert(slate):
    _fail_the_next_send(slate)
    slate.full_run()
    slate.settings = {"notify_lineups": {ETR.key: False}}
    slate.full_run()
    slate.settings = {}
    slate.clock.now = at(18, 50)

    slate.full_run(TWO_SWAPS)

    assert slate.check_messages() == []
    assert len(slate.bot.messages) == 1


def test_a_lineup_back_to_the_posted_one_after_a_failed_swaps_check_sends_one_message(slate):
    slate.morning_then(at(18, 46))
    _fail_the_next_send(slate)
    slate.full_run(TWO_SWAPS)
    slate.clock.now = at(18, 51)

    slate.full_run()

    (message,) = slate.bot.messages
    assert message.startswith("**✅ Lineup check: no changes since 6:51 PM**")
    assert slate.etr_state()["undelivered"] is False


def test_swaps_the_alert_delivered_since_are_not_reported_again(slate):
    slate.morning_then(at(18, 46))
    _fail_the_next_send(slate)
    slate.full_run(TWO_SWAPS)
    slate.tipoffs = None
    slate.full_run(TWO_SWAPS)
    slate.tipoffs, slate.bot = {"AAA": at(19)}, RecordingSender()

    slate.saved_run()

    assert slate.bot.messages[0].startswith("**✅ Lineup check")


@pytest.mark.parametrize(
    "optimal",
    [{}, {AVERAGED.key: opto(AVERAGED.key, [lineup_entry(AVERAGED.key, "Al Alder", "PG", 30.0)])}],
    ids=["no lineup at all", "another metric's only"],
)
def test_new_projections_with_no_etr_lineup_leave_the_old_one_unchecked(slate, optimal):
    slate.morning_then(at(18, 50))

    slate.run_without_etr_lineup(optimal)
    slate.saved_run()
    assert slate.check_messages() == []

    slate.full_run()
    assert len(slate.check_messages()) == 1


def test_a_run_with_no_etr_data_still_checks_the_saved_lineup(slate):
    slate.morning_then(at(18, 50))

    slate.run_without_etr_lineup({}, etr_data_available=False)

    assert len(slate.check_messages()) == 1


def test_a_failing_check_leaves_the_alert_and_the_state_as_they_would_be(slate, caplog):
    slate.morning_then(at(18, 50))
    slate.schedule_error = RuntimeError("boom")

    with caplog.at_level(logging.ERROR):
        slate.full_run(TWO_SWAPS)

    assert "LINEUP_CHECK_FAILED" in caplog.text
    assert len(slate.bot.messages) == 1
    assert slate.check_messages() == []
    assert slate.names_in("current_lineup") == list(TWO_SWAPS)
    assert slate.names_in("last_notified_lineup") == list(TWO_SWAPS)


def test_a_failing_check_of_the_saved_lineup_does_not_end_a_run_with_new_data(slate, caplog):
    slate.morning_then(at(18, 50))
    slate.schedule_error = RuntimeError("boom")

    with caplog.at_level(logging.ERROR):
        slate.run_without_etr_lineup({}, etr_data_available=False)

    assert "LINEUP_CHECK_FAILED" in caplog.text


def test_after_the_check_the_schedule_is_not_read_again_that_day(slate):
    slate.morning_then(at(18, 46))
    slate.saved_run()
    reads = slate.schedule_reads

    slate.clock.now = at(18, 51)
    slate.saved_run()
    slate.full_run()

    assert slate.schedule_reads == reads
    assert len(slate.check_messages()) == 1
