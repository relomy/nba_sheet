import json
import logging
from datetime import UTC, date, datetime, timedelta

import pytest

from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, AFTER_LAST_TIP, EtrCooldown
from nba_sheet.services.slate_window import SlateWindow, resolve_slate_window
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


def _cooldown(tmp_path, clock, window: SlateWindow | None = WINDOW) -> EtrCooldown:
    return EtrCooldown(tmp_path / "etr_cooldown.json", clock, lambda _now: window)


def _until(tmp_path) -> datetime:
    return datetime.fromisoformat(json.loads((tmp_path / "etr_cooldown.json").read_text())["do_not_contact_before"])


def test_slate_window_starts_sixty_minutes_before_first_tip() -> None:
    assert WINDOW.start == START


@pytest.mark.parametrize(
    ("now", "window", "gap"),
    [
        (NOON, WINDOW, 15 * MIN),
        (START, WINDOW, 5 * MIN),
        (LAST - 10 * MIN, WINDOW, 5 * MIN),
        (NOON, None, 15 * MIN),
    ],
)
def test_interval_follows_the_slate(tmp_path, now, window, gap) -> None:
    clock = FakeClock(now)
    assert _cooldown(tmp_path, clock, window).begin().allowed
    clock.now = now + gap - 2 * MIN
    decision = _cooldown(tmp_path, clock, window).begin()
    assert (decision.allowed, decision.category, decision.until) == (False, "interval_not_elapsed", now + gap)
    clock.now = now + gap
    assert _cooldown(tmp_path, clock, window).begin().allowed


@pytest.mark.parametrize(("now", "gap"), [(NOON, 15 * MIN), (START, 5 * MIN)])
def test_interval_tolerates_cron_start_jitter(tmp_path, now, gap) -> None:
    clock = FakeClock(now)
    assert _cooldown(tmp_path, clock).begin().allowed
    clock.now = now + gap - 2 * MIN
    decision = _cooldown(tmp_path, clock).begin()
    assert (decision.allowed, decision.category) == (False, "interval_not_elapsed")
    clock.now = now + gap - timedelta(seconds=2)
    assert _cooldown(tmp_path, clock).begin().allowed


def test_interval_of_the_moment_of_the_check_applies(tmp_path) -> None:
    clock = FakeClock(START - 10 * MIN)
    _cooldown(tmp_path, clock).begin()
    clock.now = START - 2 * MIN  # pre-window: 15 min, 8 elapsed
    assert not _cooldown(tmp_path, clock).begin().allowed
    clock.now = START  # window open: 5 min, 10 elapsed
    assert _cooldown(tmp_path, clock).begin().allowed


@pytest.mark.parametrize("now", [LAST, LAST + 5 * HOUR])
def test_after_last_tip_skips_and_writes_nothing(tmp_path, now) -> None:
    decision = _cooldown(tmp_path, FakeClock(now)).begin()
    assert (decision.allowed, decision.category, decision.until) == (False, AFTER_LAST_TIP, None)
    assert not (tmp_path / "etr_cooldown.json").exists()


def test_no_games_never_skips_for_being_late(tmp_path) -> None:
    assert _cooldown(tmp_path, FakeClock(LAST + 5 * HOUR), None).begin().allowed


def test_before_the_window_cooldown_runs_one_two_four_four_hours(tmp_path) -> None:
    clock = FakeClock(datetime(2026, 12, 12, 1, 0, tzinfo=UTC))
    for hours in (1, 2, 4, 4):
        cooldown = _cooldown(tmp_path, clock)
        assert cooldown.begin().allowed
        cooldown.record_failure("unusable_projections")
        assert _until(tmp_path) == clock.now + hours * HOUR
        clock.now = _until(tmp_path)


def test_resume_time_never_extends_past_the_window_start(tmp_path) -> None:
    clock = FakeClock(START - 30 * MIN)
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("unusable_projections")  # 1 h would be START + 30 min
    assert _until(tmp_path) == START
    clock.now = START - timedelta(seconds=1)
    assert not _cooldown(tmp_path, clock).begin().allowed
    clock.now = START
    assert _cooldown(tmp_path, clock).begin().allowed


def test_stored_cooldown_is_clamped_to_the_window_start_when_read(tmp_path) -> None:
    clock = FakeClock()
    _cooldown(tmp_path, clock).begin()
    path = tmp_path / "etr_cooldown.json"
    state = json.loads(path.read_text())
    state.update(last_category="error", do_not_contact_before=(NOON + 12 * HOUR).isoformat())
    path.write_text(json.dumps(state))
    decision = _cooldown(tmp_path, clock).peek()
    assert (decision.allowed, decision.category, decision.until) == (False, "error", START)


def test_cooldown_cap_is_thirty_minutes_inside_the_window(tmp_path) -> None:
    clock = FakeClock(START + 10 * MIN)
    for _ in range(3):
        cooldown = _cooldown(tmp_path, clock)
        assert cooldown.begin().allowed
        cooldown.record_failure("unusable_projections")
        assert _until(tmp_path) == clock.now + 30 * MIN
        clock.now = _until(tmp_path)


@pytest.mark.parametrize(
    ("now", "window", "wait"),
    [
        (NOON, WINDOW, 4 * HOUR),
        (START - 30 * MIN, WINDOW, 30 * MIN),
        (START + 10 * MIN, WINDOW, 30 * MIN),
        (NOON, None, 4 * HOUR),
    ],
)
def test_block_page_starts_the_cap_in_force(tmp_path, now, window, wait) -> None:
    clock = FakeClock(now)
    cooldown = _cooldown(tmp_path, clock, window)
    cooldown.begin()
    cooldown.record_failure(ACCOUNT_BLOCKED)
    assert _until(tmp_path) == now + wait


def test_block_page_before_the_window_is_bounded_by_the_window_start(tmp_path) -> None:
    clock = FakeClock(START - 90 * MIN)
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure(ACCOUNT_BLOCKED)
    assert _until(tmp_path) == START


def test_failure_after_a_block_stays_at_the_cap(tmp_path) -> None:
    clock = FakeClock(datetime(2026, 12, 12, 1, 0, tzinfo=UTC))
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure(ACCOUNT_BLOCKED)
    clock.now = _until(tmp_path)
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("unusable_projections")
    assert _until(tmp_path) == clock.now + 4 * HOUR


@pytest.mark.parametrize("now", [NOON, START - MIN, START + 20 * MIN, LAST - MIN, LAST + HOUR])
@pytest.mark.parametrize("window", [WINDOW, None])
@pytest.mark.parametrize("attempt_ago", [None, 3 * MIN, 20 * MIN])
@pytest.mark.parametrize("cooldown_for", [None, 2 * HOUR])
def test_peek_and_begin_make_the_same_decision(tmp_path, now, window, attempt_ago, cooldown_for) -> None:
    state = {"version": 1, "failure_count": 1, "last_category": "error"}
    if attempt_ago is not None:
        state["last_attempt_at"] = (now - attempt_ago).isoformat()
    if cooldown_for is not None:
        state["do_not_contact_before"] = (now + cooldown_for).isoformat()
    (tmp_path / "etr_cooldown.json").write_text(json.dumps(state))
    peeked = _cooldown(tmp_path, FakeClock(now), window).peek()
    assert _cooldown(tmp_path, FakeClock(now), window).begin() == peeked


def _tips(*hours: int) -> dict[str, datetime]:
    return {f"T{i}": datetime(2026, 12, 13, h, 0, tzinfo=UTC) for i, h in enumerate(hours)}


def test_window_comes_from_the_cache_first_and_last_tip(tmp_path) -> None:
    seen: list[date] = []

    def read_cache(day: date) -> dict[str, datetime]:
        seen.append(day)
        return _tips(1, 4, 2)

    def fetch(_day: date) -> dict[str, datetime]:
        raise AssertionError("cache hit must not reach the schedule service")

    window = resolve_slate_window(datetime(2026, 12, 13, 2, 0, tzinfo=UTC), read_cache, fetch)
    assert window == SlateWindow(first_tip=_tips(1)["T0"], last_tip=_tips(4)["T0"])
    assert seen == [date(2026, 12, 12)]  # 21:00 Eastern the evening before


def test_empty_cache_falls_back_to_the_schedule_service() -> None:
    window = resolve_slate_window(NOON, lambda _d: {}, lambda _d: _tips(1, 3))
    assert window == SlateWindow(first_tip=_tips(1)["T0"], last_tip=_tips(3)["T0"])


def test_no_games_gives_no_window() -> None:
    assert resolve_slate_window(NOON, lambda _d: {}, lambda _d: {}) is None


def test_cache_reader_reads_the_days_file_without_creating_anything(tmp_path, monkeypatch) -> None:
    from nba_sheet.services.implementations.schedule.nba_schedule_service import read_cached_tipoffs

    cache = tmp_path / "schedule_cache"
    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(cache))
    assert read_cached_tipoffs(date(2026, 12, 12)) == {}
    assert not cache.exists()
    cache.mkdir()
    (cache / "2026-12-12.json").write_text(
        json.dumps({"tipoffs": {"BOS": "2026-12-13T00:30:00+00:00"}, "matchups": {}})
    )
    assert read_cached_tipoffs(date(2026, 12, 12)) == {"BOS": datetime(2026, 12, 13, 0, 30, tzinfo=UTC)}


def test_after_last_tip_skip_logs_why_and_that_etr_resumes_next_day(caplog) -> None:
    import nba_sheet.services.run_setup as setup_mod
    from nba_sheet.services.etr_cooldown import CooldownDecision
    from tests.typed_fixtures import services

    svc = services(etr_decision=CooldownDecision(False, AFTER_LAST_TIP, None))
    with caplog.at_level(logging.INFO):
        update = setup_mod.fetch_etr_update(svc, NOON, logging.getLogger("t"), now=FIXED_NOW)
    assert update.changed is False
    assert "tipped off" in caplog.text
    assert "resumes the next day" in caplog.text


def test_terminal_cooldown_reports_later_interval_and_preserves_pre_tip_protection(tmp_path):
    now = FIRST - 10 * MIN
    path = tmp_path / "state.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "last_category": "rate_limited",
                "last_attempt_at": now.isoformat(),
                "do_not_contact_before": (now + MIN).isoformat(),
            }
        )
    )
    decision = EtrCooldown(path, FakeClock(now), lambda _: WINDOW, nba_scheduling=True).peek()

    assert (decision.allowed, decision.category, decision.until) == (False, "rate_limited", now + 5 * MIN)


def test_pre_release_skip_reports_later_cooldown(tmp_path):
    now = datetime(2026, 12, 12, 16, 45, tzinfo=UTC)
    path = tmp_path / "state.json"
    until = now + HOUR
    state = json.dumps(
        {
            "version": 1,
            "last_category": "rate_limited",
            "last_attempt_at": now.isoformat(),
            "do_not_contact_before": until.isoformat(),
        }
    )
    path.write_text(state)
    decision = EtrCooldown(path, FakeClock(now), lambda _: WINDOW, nba_scheduling=True).begin()

    assert (decision.allowed, decision.category, decision.until) == (False, "nba_schedule", until)
    assert decision.nba_release == datetime(2026, 12, 12, 17, 0, tzinfo=UTC)
    assert path.read_text() == state


@pytest.mark.parametrize(
    ("first_tip", "last_attempt", "cooldown_min", "used_override", "expected"),
    [
        ((18, 5), (16, 59), 0, False, (17, 5)),
        ((17, 10), (16, 38), 21, False, (16, 55)),
        ((17, 10), (16, 38), 21, True, (16, 59)),
    ],
)
def test_release_reporting_accounts_for_upcoming_slate_boundaries(
    tmp_path, first_tip, last_attempt, cooldown_min, used_override, expected
):
    def on_day(hour, minute):
        return datetime(2026, 12, 12, hour, minute, tzinfo=UTC)

    window = SlateWindow(on_day(*first_tip), LAST)
    attempted = on_day(*last_attempt)
    path = tmp_path / "state.json"
    state = {"version": 1, "last_attempt_at": attempted.isoformat()}
    if cooldown_min:
        state.update(
            last_category="unusable_projections",
            do_not_contact_before=(attempted + cooldown_min * MIN).isoformat(),
        )
    if used_override:
        state["pre_tip_attempt_slate"] = window.slate_key
    path.write_text(json.dumps(state))
    now = attempted + timedelta(seconds=15)

    decision = EtrCooldown(path, FakeClock(now), lambda _: window, nba_scheduling=True).peek()

    assert (decision.category, decision.until) == ("nba_schedule", on_day(*expected))
