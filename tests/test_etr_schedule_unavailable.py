"""Review 2 of spec #187: window cap on old state, schedule unavailable vs no games, pre-tip on write failure."""

import json
import logging
from datetime import UTC, date, datetime, timedelta

import pytest

from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.slate_window import ScheduleUnavailable, SlateWindow, resolve_slate_window
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import FakeClock

pytestmark = pytest.mark.usefixtures("frozen_now")

NOON = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
FIRST = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)
LAST = datetime(2026, 12, 13, 3, 0, tzinfo=UTC)
START = FIRST - timedelta(minutes=60)
WINDOW = SlateWindow(first_tip=FIRST, last_tip=LAST)
MIN = timedelta(minutes=1)
HOUR = timedelta(hours=1)


def _unavailable(_now: datetime) -> SlateWindow | None:
    raise ScheduleUnavailable("schedule down")


def _write(tmp_path, **fields) -> None:
    (tmp_path / "etr_cooldown.json").write_text(json.dumps({"version": 1, **fields}))


def _until(tmp_path) -> datetime:
    return datetime.fromisoformat(json.loads((tmp_path / "etr_cooldown.json").read_text())["do_not_contact_before"])


def test_old_state_with_a_twelve_hour_resume_blocks_at_most_the_cap_inside_the_window(tmp_path) -> None:
    now = START + 10 * MIN
    _write(
        tmp_path,
        failure_count=3,
        last_category="error",
        last_attempt_at=(now - 1 * MIN).isoformat(),
        do_not_contact_before=(now + 12 * HOUR).isoformat(),
    )
    clock = FakeClock(now)
    decision = EtrCooldown(tmp_path / "etr_cooldown.json", clock, lambda _n: WINDOW).begin()
    assert (decision.allowed, decision.until) == (False, now - 1 * MIN + 30 * MIN)
    clock.now = now + 29 * MIN
    assert EtrCooldown(tmp_path / "etr_cooldown.json", clock, lambda _n: WINDOW).begin().allowed


def test_resolve_raises_unavailable_and_logs_a_warning_when_the_schedule_fails(caplog) -> None:
    def boom(_d: date) -> dict[str, datetime]:
        raise OSError("schedule down")

    with caplog.at_level(logging.WARNING), pytest.raises(ScheduleUnavailable):
        resolve_slate_window(NOON, lambda _d: {}, boom)
    assert "schedule down" in caplog.text


def test_unavailable_schedule_attempts_etr_under_the_daytime_interval(tmp_path) -> None:
    clock = FakeClock(START + 10 * MIN)
    path = tmp_path / "etr_cooldown.json"
    assert EtrCooldown(path, clock, _unavailable).begin().allowed
    clock.now += 14 * MIN
    assert not EtrCooldown(path, clock, _unavailable).begin().allowed
    clock.now += 1 * MIN
    assert EtrCooldown(path, clock, _unavailable).begin().allowed


def test_nba_early_tip_waits_until_thirty_minutes_before_tip_without_writing(tmp_path) -> None:
    first = datetime(2026, 7, 14, 15, 0, tzinfo=UTC)
    release = datetime(2026, 7, 14, 14, 30, tzinfo=UTC)
    clock = FakeClock(release - MIN)
    path = tmp_path / "etr_cooldown.json"
    cooldown = EtrCooldown(path, clock, lambda _n: SlateWindow(first, first), nba_scheduling=True)

    decision = cooldown.begin()
    assert (decision.allowed, decision.category, decision.until) == (False, "nba_schedule", release)
    assert cooldown.peek() == decision
    assert not path.exists()
    clock.now = release
    assert cooldown.begin().allowed


@pytest.mark.parametrize(("month", "release_hour"), [(1, 17), (7, 16)])
def test_nba_regular_tip_waits_for_eastern_noon(tmp_path, month, release_hour) -> None:
    first = datetime(2026, month, 14, 23, 0, tzinfo=UTC)
    release = datetime(2026, month, 14, release_hour, 0, tzinfo=UTC)
    clock = FakeClock(release - MIN)
    cooldown = EtrCooldown(tmp_path / "state.json", clock, lambda _n: SlateWindow(first, first), nba_scheduling=True)

    assert cooldown.begin().until == release
    clock.now = release
    assert cooldown.begin().allowed


def test_nba_schedule_unavailable_falls_back_at_eastern_1130(tmp_path) -> None:
    fallback = datetime(2026, 7, 14, 15, 30, tzinfo=UTC)
    clock = FakeClock(fallback - MIN)
    path = tmp_path / "state.json"
    cooldown = EtrCooldown(path, clock, _unavailable, nba_scheduling=True)

    decision = cooldown.begin()
    assert (decision.category, decision.until) == ("nba_schedule", fallback)
    assert not path.exists()
    clock.now = fallback
    assert cooldown.begin().allowed


def test_nba_day_off_leaves_shared_failure_visible_and_untouched(tmp_path) -> None:
    path = tmp_path / "etr_cooldown.json"
    clock = FakeClock(NOON)
    shared = EtrCooldown(path, clock)
    assert shared.begin().allowed
    assert shared.record_failure("rate_limited")
    saved = path.read_bytes()

    nba = EtrCooldown(path, clock, lambda _n: None, nba_scheduling=True)
    decision = nba.begin()
    assert (decision.allowed, decision.category, decision.until) == (False, "nba_schedule", None)
    assert path.read_bytes() == saved
    decision = shared.peek()
    assert (decision.allowed, decision.category, decision.until) == (False, "rate_limited", NOON + 4 * HOUR)


def test_failure_while_schedule_unavailable_records_no_long_cooldown(tmp_path) -> None:
    clock = FakeClock(START + 10 * MIN)
    for _ in range(4):
        cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", clock, _unavailable)
        cooldown.begin()
        cooldown.record_failure("error")
        assert _until(tmp_path) <= clock.now + 30 * MIN
        clock.now += 16 * MIN


def test_schedule_is_looked_up_once_per_run(tmp_path) -> None:
    calls: list[datetime] = []

    def source(now: datetime) -> SlateWindow | None:
        calls.append(now)
        return WINDOW

    cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", FakeClock(START + 10 * MIN), source)
    cooldown.begin()
    cooldown.record_login_failure()
    cooldown.record_failure("error")
    cooldown.pre_tip_attempt_failed()
    cooldown.alert_view()
    assert len(calls) == 1


def test_pre_tip_override_is_not_blocked_by_a_failed_state_write(tmp_path, monkeypatch) -> None:
    now = FIRST - 10 * MIN
    _write(tmp_path, failure_count=1, last_category="error", do_not_contact_before=(now + 20 * MIN).isoformat())
    cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", FakeClock(now), lambda _n: WINDOW)
    monkeypatch.setattr("nba_sheet.services.etr_cooldown.atomic_write_text", _raise)
    decision = cooldown.begin()
    assert (decision.allowed, decision.pre_tip_override) == (True, True)


def test_ordinary_attempt_still_fails_closed_when_the_state_cannot_be_written(tmp_path, monkeypatch) -> None:
    cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", FakeClock(NOON), lambda _n: WINDOW)
    monkeypatch.setattr("nba_sheet.services.etr_cooldown.atomic_write_text", _raise)
    assert cooldown.begin().category == "state_write_failed"


def _raise(*_a, **_k) -> None:
    raise OSError("disk full")


def test_strict_schedule_lookup_raises_instead_of_reporting_no_games(tmp_path, monkeypatch) -> None:
    from nba_sheet.services.implementations.schedule import nba_schedule_service as sched

    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(sched, "_try_live_scoreboard_for", lambda *_a, **_kw: ({}, {}))

    def boom(**_kw):
        raise OSError("stats down")

    monkeypatch.setattr(sched.stats_scoreboard, "ScoreboardV2", boom)
    day = date(2026, 12, 12)
    with pytest.raises(OSError):
        sched.get_team_tipoffs_strict(day, now=FIXED_NOW)
    assert not (tmp_path / "cache" / "2026-12-12.json").exists()
    assert sched.get_team_tipoffs(day, now=FIXED_NOW) == {}  # the lenient lookup still reads a failure as no games


def test_unparseable_stats_tip_is_unavailable_instead_of_confirming_zero_games(tmp_path, monkeypatch) -> None:
    from types import SimpleNamespace

    from pandas import DataFrame

    from nba_sheet.services.implementations.schedule import nba_schedule_service as sched

    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(sched, "_try_live_scoreboard_for", lambda *_a, **_kw: ({}, {}))
    header = SimpleNamespace(get_data_frame=lambda: DataFrame([{"GAME_STATUS_TEXT": "TBD"}]))
    monkeypatch.setattr(sched.stats_scoreboard, "ScoreboardV2", lambda **_kw: SimpleNamespace(game_header=header))

    with pytest.raises(ScheduleUnavailable):
        resolve_slate_window(FIXED_NOW, lambda _day: {}, lambda day: sched.get_team_tipoffs_strict(day, now=FIXED_NOW))
