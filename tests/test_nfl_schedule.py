"""Kickoff lookups from the nflverse schedule, and the cache around its fetch."""

import logging
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from nba_sheet.services import nfl_schedule
from nba_sheet.services.nfl_schedule import Schedule, load_schedule, parse_schedule
from tests.nfl_schedule_helpers import DECIDED_WEEK_18, schedule_csv

NOW = datetime(2026, 12, 26, 15, 0, tzinfo=UTC)
LAR_SEA = datetime(2026, 12, 27, 21, 25, tzinfo=UTC)  # 4:25 PM EST


def lar_sea(schedule: Schedule | None) -> datetime | None:
    assert schedule is not None
    return schedule.kickoff("LAR", "SEA", date(2026, 12, 26))


def test_normal_match_is_utc_and_either_order() -> None:
    schedule = parse_schedule(schedule_csv())
    expected = datetime(2026, 12, 27, 21, 25, tzinfo=UTC)  # 4:25 PM EST
    assert schedule.kickoff("LAR", "SEA", date(2026, 12, 26)) == expected
    assert schedule.kickoff("SEA", "LAR", date(2026, 12, 26)) == expected


def test_nflverse_la_matches_etr_lar_and_etr_jac_matches_jax() -> None:
    schedule = parse_schedule(schedule_csv())
    assert "LAR" in schedule.teams
    assert "LA" not in schedule.teams
    assert schedule.kickoff("JAC", "NE", date(2026, 12, 27)) == datetime(2026, 12, 27, 18, 0, tzinfo=UTC)


def test_no_match_gives_no_kickoff() -> None:
    schedule = parse_schedule(schedule_csv())
    assert schedule.kickoff("LAR", "KC", date(2026, 12, 26)) is None
    assert schedule.kickoff("LAR", "SEA", date(2026, 12, 28)) is None  # already played
    assert schedule.kickoff("DEN", "KC", date(2026, 12, 19)) is None  # more than 8 days away
    assert schedule.kickoff("DEN", "KC", date(2026, 12, 20)) == datetime(2026, 12, 29, 1, 15, tzinfo=UTC)


def test_unset_week_18_times_are_unknown_until_they_differ() -> None:
    assert parse_schedule(schedule_csv()).kickoff("SEA", "LAR", date(2026, 12, 30)) is None
    decided = parse_schedule(schedule_csv(*DECIDED_WEEK_18))
    assert decided.kickoff("SEA", "LAR", date(2026, 12, 30)) == datetime(2027, 1, 3, 21, 25, tzinfo=UTC)


def test_not_a_schedule_is_rejected() -> None:
    with pytest.raises(ValueError):
        parse_schedule("game_id\n")
    with pytest.raises(KeyError):
        parse_schedule("a,b\n1,2\n")


def _fetch_text(calls: list[str]):
    def fetch(url: str) -> str:
        calls.append(url)
        return schedule_csv()

    return fetch


def _fail(url: str) -> str:
    raise OSError("no network")


def test_a_truncated_schedule_is_not_one() -> None:
    with pytest.raises(ValueError):
        parse_schedule(schedule_csv() + "2026,REG")


def test_a_date_out_of_range_is_not_a_schedule(tmp_path: Path) -> None:
    text = schedule_csv("g,2026,REG,17,9999-12-31,Friday,23:30,SEA,LA")
    with pytest.raises(ValueError):
        parse_schedule(text)
    assert load_schedule(tmp_path / "none.csv", NOW, lambda url: text) is None


def test_a_truncated_fetch_keeps_the_good_copy_or_gives_none(tmp_path: Path) -> None:
    truncated = schedule_csv() + "g,2026,REG,17,2026-12-27"
    assert load_schedule(tmp_path / "none.csv", NOW, lambda url: truncated) is None
    cache = tmp_path / "schedule.csv"
    load_schedule(cache, NOW, _fetch_text([]))
    assert lar_sea(load_schedule(cache, NOW + timedelta(hours=2), lambda url: truncated)) == LAR_SEA


def test_a_truncated_copy_is_refetched(tmp_path: Path) -> None:
    cache = tmp_path / "schedule.csv"
    cache.write_text(schedule_csv() + "g,2026,REG,17,2026-12-27")
    os.utime(cache, (NOW.timestamp(), NOW.timestamp()))
    calls: list[str] = []
    assert lar_sea(load_schedule(cache, NOW, _fetch_text(calls))) == LAR_SEA
    assert len(calls) == 1


def test_fetch_saves_a_copy_and_the_copy_is_used_for_an_hour(tmp_path: Path) -> None:
    cache, calls = tmp_path / "schedule.csv", []
    assert lar_sea(load_schedule(cache, NOW, _fetch_text(calls))) == LAR_SEA
    assert calls == [nfl_schedule.SCHEDULE_URL]
    assert lar_sea(load_schedule(cache, NOW + timedelta(minutes=59), _fetch_text(calls))) == LAR_SEA
    assert len(calls) == 1
    assert lar_sea(load_schedule(cache, NOW + timedelta(hours=1), _fetch_text(calls))) == LAR_SEA
    assert len(calls) == 2


def test_failed_fetch_uses_the_last_good_copy(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    cache = tmp_path / "schedule.csv"
    load_schedule(cache, NOW, _fetch_text([]))
    with caplog.at_level(logging.WARNING):
        schedule = load_schedule(cache, NOW + timedelta(hours=3), _fail)
    assert lar_sea(schedule) == LAR_SEA
    assert "NFL_SCHEDULE_FETCH_FAILED" in caplog.text


def test_failed_fetch_without_a_copy_gives_none(tmp_path: Path) -> None:
    assert load_schedule(tmp_path / "schedule.csv", NOW, _fail) is None


def test_a_fetch_that_is_not_a_schedule_keeps_the_good_copy(tmp_path: Path) -> None:
    cache = tmp_path / "schedule.csv"
    load_schedule(cache, NOW, _fetch_text([]))
    good = cache.read_text()
    assert lar_sea(load_schedule(cache, NOW + timedelta(hours=2), lambda url: "<html>")) == LAR_SEA
    assert cache.read_text() == good


def test_an_unreadable_copy_is_refetched(tmp_path: Path) -> None:
    cache = tmp_path / "schedule.csv"
    cache.write_text("garbage\n")
    os.utime(cache, (NOW.timestamp(), NOW.timestamp()))
    calls: list[str] = []
    assert lar_sea(load_schedule(cache, NOW, _fetch_text(calls))) == LAR_SEA
    assert len(calls) == 1
