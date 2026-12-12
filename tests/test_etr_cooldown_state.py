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


@pytest.mark.parametrize(("failures", "hours"), [(1, 1), (2, 2), (3, 4), (4, 8), (5, 12), (6, 12)])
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


def test_block_jumps_to_twelve_hours_and_next_failure_stays_capped(tmp_path) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("account_blocked")
    assert datetime.fromisoformat(_state(tmp_path)["do_not_contact_before"]) == T0 + timedelta(hours=12)
    clock.now = T0 + timedelta(hours=12)
    cooldown = _cooldown(tmp_path, clock)
    assert cooldown.begin().allowed
    cooldown.record_failure("sign_in_required")
    assert datetime.fromisoformat(_state(tmp_path)["do_not_contact_before"]) == clock.now + timedelta(hours=12)


def test_active_cooldown_blocks_until_exactly_resume_time(tmp_path) -> None:
    clock = _Clock()
    cooldown = _cooldown(tmp_path, clock)
    cooldown.begin()
    cooldown.record_failure("account_blocked")
    resume = T0 + timedelta(hours=12)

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
