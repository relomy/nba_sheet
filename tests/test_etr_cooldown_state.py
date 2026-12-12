import json
import logging
import os
from datetime import datetime, timedelta, timezone

import pytest

from nba_sheet.services.etr_cooldown import EtrCooldown

T0 = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


class _Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def _cooldown(tmp_path, clock=None) -> EtrCooldown:
    return EtrCooldown(tmp_path / "etr_cooldown.json", clock or _Clock())


def _state(tmp_path) -> dict:
    return json.loads((tmp_path / "etr_cooldown.json").read_text())


def test_no_file_allows_contact_and_records_attempt(tmp_path) -> None:
    cooldown = _cooldown(tmp_path)
    decision = cooldown.begin()
    assert decision.allowed is True
    state = _state(tmp_path)
    assert state["version"] == 1
    assert state["last_attempt_at"] == T0.isoformat()
    assert state["failure_count"] == 0


@pytest.mark.parametrize("contents", ["", "{not json", "[]", json.dumps({"version": 99, "failure_count": 3})])
def test_unreadable_or_unknown_version_file_is_no_history(tmp_path, caplog, contents) -> None:
    (tmp_path / "etr_cooldown.json").write_text(contents)
    with caplog.at_level(logging.WARNING):
        decision = _cooldown(tmp_path).begin()
    assert decision.allowed is True
    assert "ETR cooldown state" in caplog.text
    assert _state(tmp_path)["failure_count"] == 0


@pytest.mark.parametrize(("failures", "hours"), [(1, 1), (2, 2), (3, 4), (4, 4)])
def test_failures_grow_cooldown_to_cap(tmp_path, failures, hours) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    for _ in range(failures):
        clock.now = clock.now + timedelta(days=1)
        cooldown = _cooldown(tmp_path, clock)
        assert cooldown.begin().allowed
        cooldown.record_failure("unusable_projections")
    state = _state(tmp_path)
    assert state["failure_count"] == failures
    assert state["last_category"] == "unusable_projections"
    assert datetime.fromisoformat(state["do_not_contact_before"]) == clock.now + timedelta(hours=hours)


def test_block_jumps_to_four_hours_and_next_failure_stays_capped(tmp_path) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("account_blocked")
    assert datetime.fromisoformat(_state(tmp_path)["do_not_contact_before"]) == T0 + timedelta(hours=4)
    clock.now = T0 + timedelta(hours=4)
    cooldown = _cooldown(tmp_path, clock)
    assert cooldown.begin().allowed
    cooldown.record_failure("sign_in_required")
    assert datetime.fromisoformat(_state(tmp_path)["do_not_contact_before"]) == clock.now + timedelta(hours=4)


def test_active_cooldown_blocks_until_exactly_resume_time(tmp_path) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("account_blocked")
    resume = T0 + timedelta(hours=4)

    clock.now = resume - timedelta(seconds=1)
    decision = _cooldown(tmp_path, clock).begin()
    assert (decision.allowed, decision.category, decision.until) == (False, "account_blocked", resume)

    clock.now = resume
    assert _cooldown(tmp_path, clock).begin().allowed is True


def test_success_clears_cooldown(tmp_path) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("error")
    clock.now = T0 + timedelta(hours=1)
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_success()
    state = _state(tmp_path)
    assert state["failure_count"] == 0
    assert state["do_not_contact_before"] is None


def test_state_holds_only_cooldown_fields(tmp_path) -> None:
    cooldown = _cooldown(tmp_path)
    cooldown.begin()
    cooldown.record_failure("sign_in_required")
    assert set(_state(tmp_path)) == {
        "version",
        "failure_count",
        "last_category",
        "last_attempt_at",
        "do_not_contact_before",
        "login_failure_count",
        "login_do_not_contact_before",
        "pre_tip_attempt_slate",
        "pre_tip_attempt_failed",
        "alerted",
        "stale_alerted_slate",
        "failing_alerted_slate",
    }


def test_failed_write_leaves_previous_file(tmp_path, monkeypatch) -> None:
    cooldown = _cooldown(tmp_path)
    cooldown.begin()
    before = (tmp_path / "etr_cooldown.json").read_text()

    def boom(_fd):
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", boom)
    cooldown.record_failure("error")
    assert (tmp_path / "etr_cooldown.json").read_text() == before


def test_write_failure_at_start_skips_etr(tmp_path, monkeypatch, caplog) -> None:
    def boom(_fd):
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", boom)
    with caplog.at_level(logging.ERROR):
        decision = _cooldown(tmp_path).begin()
    assert decision.allowed is False
    assert "Failed to write ETR cooldown state" in caplog.text


def test_interval_skip_does_not_move_last_attempt(tmp_path) -> None:
    clock = _Clock()
    _cooldown(tmp_path, clock).begin()
    clock.now = T0 + timedelta(minutes=5)
    assert not _cooldown(tmp_path, clock).begin().allowed
    assert _state(tmp_path)["last_attempt_at"] == T0.isoformat()


def test_later_of_cooldown_and_interval_is_reported(tmp_path) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("error")  # cooldown until 13:00; interval until 12:15
    clock.now = T0 + timedelta(minutes=10)
    decision = _cooldown(tmp_path, clock).begin()
    assert (decision.category, decision.until) == ("error", T0 + timedelta(hours=1))

    state = _state(tmp_path)  # a cooldown that ends before the 15 min interval does
    state.update(do_not_contact_before=(T0 + timedelta(minutes=5)).isoformat())
    (tmp_path / "etr_cooldown.json").write_text(json.dumps(state))
    decision = _cooldown(tmp_path, clock).begin()
    assert (decision.category, decision.until) == ("interval_not_elapsed", T0 + timedelta(minutes=15))


def _write_raw(tmp_path, **fields) -> None:
    state = {"version": 1, "failure_count": 0, "last_category": None, "last_attempt_at": None}
    (tmp_path / "etr_cooldown.json").write_text(json.dumps({**state, **fields}))


def _scenarios() -> dict[str, dict]:
    soon, later = (T0 + timedelta(hours=2)).isoformat(), (T0 + timedelta(hours=5)).isoformat()
    recent = (T0 - timedelta(minutes=3)).isoformat()
    old = (T0 - timedelta(hours=3)).isoformat()
    return {
        "empty": {},
        "cooldown": {"do_not_contact_before": soon, "last_category": "account_blocked"},
        "interval": {"last_attempt_at": recent},
        "interval_elapsed": {"last_attempt_at": old},
        "expired_cooldown": {"do_not_contact_before": (T0 - timedelta(minutes=1)).isoformat()},
        "cooldown_beats_interval": {
            "do_not_contact_before": later,
            "last_category": "error",
            "last_attempt_at": recent,
        },
        "interval_beats_cooldown": {
            "do_not_contact_before": (T0 - timedelta(minutes=1)).isoformat(),
            "last_attempt_at": recent,
        },
    }


@pytest.mark.parametrize("name", list(_scenarios()))
def test_peek_decides_exactly_as_begin(tmp_path, name) -> None:
    _write_raw(tmp_path, **_scenarios()[name])
    peeked = _cooldown(tmp_path).peek()
    assert _cooldown(tmp_path).begin() == peeked


@pytest.mark.parametrize("name", list(_scenarios()))
def test_peek_never_writes_the_state_file(tmp_path, name) -> None:
    _write_raw(tmp_path, **_scenarios()[name])
    path = tmp_path / "etr_cooldown.json"
    os.utime(path, (1, 1))
    before = path.read_bytes()
    _cooldown(tmp_path).peek()
    _cooldown(tmp_path).peek_login()
    assert path.read_bytes() == before
    assert path.stat().st_mtime == 1


def test_peek_with_no_file_creates_none(tmp_path) -> None:
    assert _cooldown(tmp_path).peek().allowed is True
    assert not (tmp_path / "etr_cooldown.json").exists()


def test_peek_reports_interval_category_and_resume_time(tmp_path) -> None:
    _write_raw(tmp_path, last_attempt_at=(T0 - timedelta(minutes=3)).isoformat())
    decision = _cooldown(tmp_path).peek()
    assert (decision.allowed, decision.category) == (False, "interval_not_elapsed")
    assert decision.until == T0 + timedelta(minutes=12)


def test_peek_login_reports_login_backoff_category_and_resume_time(tmp_path) -> None:
    until = T0 + timedelta(hours=1)
    _write_raw(tmp_path, login_failure_count=1, login_do_not_contact_before=until.isoformat())
    decision = _cooldown(tmp_path).peek_login()
    assert (decision.allowed, decision.category, decision.until) == (False, "requests_login_failed", until)


def test_peek_login_allows_when_backoff_over_or_absent(tmp_path) -> None:
    assert _cooldown(tmp_path).peek_login().allowed is True
    _write_raw(tmp_path, login_do_not_contact_before=(T0 - timedelta(seconds=1)).isoformat())
    assert _cooldown(tmp_path).peek_login().allowed is True


def test_suite_never_points_the_cooldown_at_the_repo_root(tmp_path) -> None:
    from nba_sheet import config as app_config

    assert app_config.etr_cooldown_path().parent == tmp_path


@pytest.mark.parametrize("bad", ["garbage", "2026-12-12T19:59:00", 7, ["x"]])
def test_bad_last_attempt_keeps_a_valid_cooldown(tmp_path, bad) -> None:
    until = T0 + timedelta(hours=4)
    _write_raw(
        tmp_path,
        failure_count=2,
        last_category="account_blocked",
        do_not_contact_before=until.isoformat(),
        last_attempt_at=bad,
    )
    decision = _cooldown(tmp_path).peek()
    assert (decision.allowed, decision.category, decision.until) == (False, "account_blocked", until)


@pytest.mark.parametrize("bad", ["garbage", "2026-12-12T19:59:00", 7])
def test_bad_cooldown_time_keeps_a_valid_interval_and_never_raises(tmp_path, bad) -> None:
    _write_raw(
        tmp_path,
        last_attempt_at=(T0 - timedelta(minutes=3)).isoformat(),
        do_not_contact_before=bad,
        login_do_not_contact_before=bad,
    )
    assert _cooldown(tmp_path).peek().category == "interval_not_elapsed"
    assert _cooldown(tmp_path).peek_login().allowed is True


def test_bad_login_field_keeps_a_valid_overall_cooldown(tmp_path) -> None:
    until = T0 + timedelta(hours=4)
    _write_raw(tmp_path, do_not_contact_before=until.isoformat(), login_failure_count="many")
    assert _cooldown(tmp_path).peek().until == until


def test_bad_field_is_logged(tmp_path, caplog) -> None:
    _write_raw(tmp_path, last_attempt_at="garbage")
    with caplog.at_level(logging.WARNING):
        _cooldown(tmp_path).peek()
    assert "last_attempt_at" in caplog.text


def _failing_fsync(monkeypatch) -> None:
    def boom(_fd):
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", boom)


@pytest.mark.parametrize(
    "record",
    [
        lambda c: c.record_success(),
        lambda c: c.record_failure("error"),
        lambda c: c.record_login_success(),
        lambda c: c.record_login_failure(),
    ],
)
def test_record_reports_a_failed_write(tmp_path, monkeypatch, record) -> None:
    cooldown = _cooldown(tmp_path)
    cooldown.begin()
    assert record(cooldown) is True
    _failing_fsync(monkeypatch)
    assert record(cooldown) is False
