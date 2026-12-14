"""The clock seam and its test lock. The only test that reads the real clock."""

import datetime

import pytest

from nba_sheet import clock
from tests import clock_lock
from tests.clock_lock import FIXED_NOW, RealClockRead, fixed_clock

EASTERN = datetime.timezone(datetime.timedelta(hours=-5))


def test_the_lock_raises_on_a_read_the_test_did_not_supply() -> None:
    with pytest.raises(RealClockRead, match="fixed_clock"):
        clock.now(datetime.UTC)


def test_fixed_clock_serves_the_moment_in_the_requested_zone_and_restores_the_lock() -> None:
    with fixed_clock(FIXED_NOW):
        assert clock.now(datetime.UTC) == FIXED_NOW
        assert clock.now(EASTERN).utcoffset() == datetime.timedelta(hours=-5)
        assert clock.now(EASTERN) == FIXED_NOW
        assert clock.now() == FIXED_NOW.astimezone().replace(tzinfo=None)
    with pytest.raises(RealClockRead):
        clock.now()


def test_as_read_in_is_the_moment_as_a_read_would_see_it() -> None:
    assert clock_lock.as_read_in(FIXED_NOW, datetime.UTC) == FIXED_NOW
    assert clock_lock.as_read_in(FIXED_NOW).tzinfo is None


def test_the_real_source_reads_the_real_clock() -> None:
    assert clock_lock.REAL_NOW is not None
    previous = clock.replace_source(clock_lock.REAL_NOW)
    try:
        before = datetime.datetime.now(datetime.UTC)
        read = clock.now(datetime.UTC)
        after = datetime.datetime.now(datetime.UTC)
    finally:
        clock.replace_source(previous)
    assert read.tzinfo is not None
    assert before <= read <= after
