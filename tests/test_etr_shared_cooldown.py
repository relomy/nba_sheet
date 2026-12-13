"""The shared ETR cooldown (#218, amends #187 story 12): one cooldown gates the requests login, the requests GET
and the browser fallback; a failed requests login starts it even when the browser then succeeds."""

import json
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, LOGIN_FAILED, EtrCooldown
from nba_sheet.services.implementations.etr.browser_login import BrowserResponse
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.slate_window import SlateWindow
from tests.etr_helpers import PROJECTION_HTML
from tests.typed_fixtures import run_config, services

T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
PREVIOUS = datetime(2026, 12, 11, 1, 34, tzinfo=UTC)
SIGN_IN = "<html>wp-login</html>"


class _Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class _FakeEtr:
    """Stands in for EtrService: login and the projections GET succeed or fail on demand."""

    login_ok = False
    blocked = False
    logins = 0
    gets = 0
    page = PROJECTION_HTML

    def __init__(self, username: str, password: str) -> None:
        self.username, self.password = username, password
        self.is_logged_in = False
        self.account_blocked = False

    def login(self) -> None:
        type(self).logins += 1
        self.is_logged_in = type(self).login_ok
        self.account_blocked = type(self).blocked

    def get(self, _url):
        type(self).gets += 1
        return SimpleNamespace(status_code=200, text=type(self).page, headers={})


class _Run:
    """One cron invocation at the run-setup seam: fake clock, state file, requests service and browser."""

    def __init__(self, tmp_path, monkeypatch, slate=None) -> None:
        _FakeEtr.login_ok, _FakeEtr.blocked, _FakeEtr.logins, _FakeEtr.gets = False, False, 0, 0
        _FakeEtr.page = PROJECTION_HTML
        self.path = tmp_path / "etr_cooldown.json"
        self.clock = _Clock()
        self.slate = slate
        self.browser_starts = 0
        self.browser_html = PROJECTION_HTML
        self.lock_held = False
        self.bot = None
        monkeypatch.setattr(setup_mod, "EtrService", _FakeEtr)
        monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
        monkeypatch.setattr(etr_provider, "fetch_projections_html", self._browser)
        real_acquire = etr_provider.acquire_lock
        monkeypatch.setattr(etr_provider, "acquire_lock", lambda path: None if self.lock_held else real_acquire(path))

    def _browser(self, *_args) -> str:
        self.browser_starts += 1
        return self.browser_html

    def invoke(self):
        cooldown = EtrCooldown(self.path, self.clock, *([self.slate] if self.slate else []))
        decision = cooldown.begin()
        service, decision = setup_mod._login_etr("u", "p", logging.getLogger("t"), decision, cooldown)
        extra = {"bot": self.bot} if self.bot else {}
        svc = services(etr_service=service, flabs_disabled=True, etr_cooldown=cooldown, etr_decision=decision, **extra)
        return setup_mod.check_update_conditions(run_config(last_updated_etr=PREVIOUS), svc)[1]

    def state(self) -> dict:
        return json.loads(self.path.read_text())

    def until(self) -> datetime:
        return datetime.fromisoformat(self.state()["do_not_contact_before"])


@pytest.fixture
def run(tmp_path, monkeypatch):
    return _Run(tmp_path, monkeypatch)


def test_login_failure_with_browser_success_starts_cooldown_and_returns_browser_projections(run) -> None:
    check = run.invoke()
    assert isinstance(check.etr_response, BrowserResponse)
    assert check.etr_projections is not None
    assert _FakeEtr.gets == 0  # the requests GET needs a login
    assert run.browser_starts == 1
    state = run.state()
    assert state["failure_count"] == 1
    assert state["last_category"] == LOGIN_FAILED
    assert run.until() == T0 + timedelta(hours=1)


def test_browser_is_not_started_while_the_cooldown_is_active(run) -> None:
    run.invoke()
    run.clock.now = T0 + timedelta(minutes=30)
    check = run.invoke()
    assert (_FakeEtr.logins, _FakeEtr.gets, run.browser_starts) == (1, 0, 1)
    assert check.etr_response is None
    assert check.last_updated_on_etr == PREVIOUS  # previous cache kept


def test_login_failure_cooldown_steps_one_two_four_hours(run) -> None:
    for hours in (1, 2, 4, 4):
        run.invoke()
        assert run.until() - run.clock.now == timedelta(hours=hours)
        run.clock.now = run.until()
    assert (_FakeEtr.logins, run.browser_starts) == (4, 4)


def test_browser_failing_after_login_failure_counts_one_failure_with_the_browser_category(run) -> None:
    run.browser_html = SIGN_IN
    run.invoke()
    state = run.state()
    assert state["failure_count"] == 1
    assert state["last_category"] == "sign_in_required"
    assert run.until() == T0 + timedelta(hours=1)


def test_block_page_from_the_login_uses_the_block_cooldown_without_the_browser(run) -> None:
    _FakeEtr.blocked = True
    run.invoke()
    assert run.browser_starts == 0
    assert run.state()["last_category"] == ACCOUNT_BLOCKED
    assert run.until() == T0 + timedelta(hours=4)


def test_requests_success_clears_the_cooldown(run) -> None:
    run.invoke()
    run.clock.now = run.until()
    _FakeEtr.login_ok = True
    check = run.invoke()
    assert not isinstance(check.etr_response, BrowserResponse)
    assert run.browser_starts == 1  # only the first run's fallback
    state = run.state()
    assert (state["failure_count"], state["do_not_contact_before"], state["last_category"]) == (0, None, None)


def test_browser_success_after_a_working_login_does_not_clear_the_cooldown(run) -> None:
    run.invoke()
    run.clock.now = run.until()
    _FakeEtr.login_ok = True
    _FakeEtr.page = SIGN_IN  # the requests GET is unusable, so the browser supplies the projections
    check = run.invoke()
    assert isinstance(check.etr_response, BrowserResponse)
    assert run.state()["failure_count"] == 1


def test_lock_held_after_login_failure_keeps_the_login_cooldown(run) -> None:
    run.lock_held = True
    run.invoke()
    assert run.browser_starts == 0
    assert run.state()["last_category"] == LOGIN_FAILED


def test_login_failure_with_browser_success_sends_no_stale_projections_alert(tmp_path, monkeypatch) -> None:
    first = T0 + timedelta(hours=1)
    window = SlateWindow(first_tip=first, last_tip=first + timedelta(hours=4))
    run = _Run(tmp_path, monkeypatch, lambda _now: window)
    sent: list[str] = []
    run.bot = SimpleNamespace(send_message=sent.append)
    run.invoke()
    assert run.state()["last_category"] == LOGIN_FAILED
    assert sent == []


def test_pre_tip_attempt_overrides_the_shared_cooldown_once(tmp_path, monkeypatch) -> None:
    first = T0 + timedelta(minutes=10)
    window = SlateWindow(first_tip=first, last_tip=first + timedelta(hours=4))
    run = _Run(tmp_path, monkeypatch, lambda _now: window)
    run.clock.now = T0 - timedelta(minutes=20)
    run.invoke()  # login failure inside the slate window, before the pre-tip window, starts a cooldown
    assert run.browser_starts == 1
    run.clock.now = T0 - timedelta(minutes=4)
    assert run.clock.now < run.until()
    run.invoke()  # pre-tip override: login and browser run despite the cooldown
    assert (_FakeEtr.logins, run.browser_starts) == (2, 2)
    assert run.state()["pre_tip_attempt_slate"] == window.slate_key
    run.clock.now = T0 - timedelta(minutes=3)
    run.invoke()  # the override is used up
    assert (_FakeEtr.logins, run.browser_starts) == (2, 2)


def test_state_file_from_before_the_shared_cooldown_loads(run) -> None:
    run.path.write_text(
        json.dumps(
            {
                "version": 1,
                "failure_count": 0,
                "last_category": None,
                "last_attempt_at": None,
                "do_not_contact_before": None,
                "login_failure_count": 3,
                "login_do_not_contact_before": (T0 + timedelta(hours=3)).isoformat(),
            }
        )
    )
    run.invoke()
    assert _FakeEtr.logins == 1
