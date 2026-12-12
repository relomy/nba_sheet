import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, EtrCooldown

T0 = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


class _Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class _FakeLogin:
    """Stands in for EtrService.login: counts attempts and succeeds or fails on demand."""

    succeed = False
    attempts = 0

    def __init__(self, *_args) -> None:
        self.is_logged_in = False
        self.account_blocked = False

    def login(self) -> None:
        type(self).attempts += 1
        self.is_logged_in = type(self).succeed


@pytest.fixture
def fake_login(monkeypatch):
    _FakeLogin.succeed, _FakeLogin.attempts = False, 0
    monkeypatch.setattr(setup_mod, "EtrService", _FakeLogin)
    return _FakeLogin


class _Invocation:
    def __init__(self, tmp_path) -> None:
        self.path = tmp_path / "etr_cooldown.json"
        self.clock = _Clock()

    def run(self) -> EtrCooldown:
        cooldown = EtrCooldown(self.path, self.clock, local_tz=timezone.utc)
        decision = cooldown.begin()
        setup_mod._login_etr("u", "p", logging.getLogger("t"), decision, cooldown)
        return cooldown

    def state(self) -> dict:
        return json.loads(self.path.read_text())


@pytest.fixture
def inv(tmp_path):
    return _Invocation(tmp_path)


def test_failing_login_is_attempted_once_per_cooldown_step(inv, fake_login) -> None:
    inv.run()
    assert fake_login.attempts == 1

    inv.clock.now = T0 + timedelta(minutes=30)
    inv.run()
    assert fake_login.attempts == 1  # still inside the 1 h step

    inv.clock.now = T0 + timedelta(hours=1)
    inv.run()
    assert fake_login.attempts == 2

    inv.clock.now = T0 + timedelta(hours=2, minutes=30)
    inv.run()
    assert fake_login.attempts == 2  # second step is 2 h

    inv.clock.now = T0 + timedelta(hours=3)
    inv.run()
    assert fake_login.attempts == 3


def test_login_failure_does_not_start_the_overall_cooldown(inv, fake_login) -> None:
    inv.run()
    state = inv.state()
    assert state["failure_count"] == 0
    assert state["do_not_contact_before"] is None

    inv.clock.now = T0 + timedelta(minutes=20)
    inv.run()
    assert inv.state()["last_attempt_at"] == inv.clock.now.isoformat()  # browser path still allowed


def test_login_exception_counts_as_login_failure(inv, monkeypatch) -> None:
    def boom(_self):
        raise OSError("down")

    monkeypatch.setattr(_FakeLogin, "login", boom)
    monkeypatch.setattr(setup_mod, "EtrService", _FakeLogin)
    inv.run()
    assert inv.state()["login_failure_count"] == 1


def test_login_success_clears_only_the_login_counter(inv, fake_login) -> None:
    inv.run()
    cooldown = EtrCooldown(inv.path, inv.clock, local_tz=timezone.utc)
    cooldown.begin()
    cooldown.record_failure("sign_in_required")
    inv.clock.now = T0 + timedelta(hours=1)
    fake_login.succeed = True
    inv.run()
    state = inv.state()
    assert state["login_failure_count"] == 0
    assert state["login_do_not_contact_before"] is None
    assert state["failure_count"] == 1
    assert state["last_category"] == "sign_in_required"


def test_overall_failure_does_not_touch_the_login_counter(inv, fake_login) -> None:
    inv.run()
    cooldown = EtrCooldown(inv.path, inv.clock, local_tz=timezone.utc)
    cooldown.begin()
    cooldown.record_failure("sign_in_required")
    state = inv.state()
    assert state["login_failure_count"] == 1
    assert state["failure_count"] == 1


def test_block_page_blocks_the_requests_login_too(inv, fake_login) -> None:
    cooldown = EtrCooldown(inv.path, inv.clock, local_tz=timezone.utc)
    cooldown.begin()
    cooldown.record_failure(ACCOUNT_BLOCKED)
    inv.clock.now = T0 + timedelta(hours=6)
    inv.run()
    assert fake_login.attempts == 0


def test_state_file_from_before_login_counter_loads(inv, fake_login) -> None:
    inv.path.write_text(
        json.dumps(
            {
                "version": 1,
                "failure_count": 0,
                "last_category": None,
                "last_attempt_at": None,
                "do_not_contact_before": None,
            }
        )
    )
    inv.run()
    assert fake_login.attempts == 1


class _BlockedLogin(_FakeLogin):
    def __init__(self, *_args) -> None:
        super().__init__()
        self.account_blocked = False

    def login(self) -> None:
        super().login()
        self.account_blocked = True


def test_block_seen_by_the_requests_login_sets_the_overall_cooldown(inv, monkeypatch, fake_login) -> None:
    monkeypatch.setattr(setup_mod, "EtrService", _BlockedLogin)
    cooldown = EtrCooldown(inv.path, inv.clock, local_tz=timezone.utc)
    decision = cooldown.begin()
    _service, after = setup_mod._login_etr("u", "p", logging.getLogger("t"), decision, cooldown)
    state = inv.state()
    assert state["last_category"] == ACCOUNT_BLOCKED
    assert state["do_not_contact_before"] == (T0 + timedelta(hours=12)).isoformat()
    assert (after.allowed, after.category) == (False, ACCOUNT_BLOCKED)
