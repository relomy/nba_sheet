import json
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from curl_cffi import requests as curl_requests

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.etr_cooldown import CooldownDecision, EtrCooldown
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.slate_window import SlateWindow
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML, FakeClock
from tests.typed_fixtures import run_config, services

pytestmark = pytest.mark.usefixtures("frozen_now")

T0 = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
PREVIOUS = datetime(2026, 12, 11, 1, 34, tzinfo=UTC)
BLOCK = "<p>We’ve noticed unusually high activity on this account.</p>"
SIGN_IN = "<html>wp-login</html>"


def _raise_curl_error() -> None:
    raise curl_requests.RequestsError("tls handshake failed")


class _Etr:
    username = "user"
    password = "pw"

    def __init__(self, html: str | None) -> None:
        self.html = html
        self.is_logged_in = html is not None
        self.gets = 0

    def get(self, _url):
        self.gets += 1
        return SimpleNamespace(status_code=200, text=self.html, headers={})


class _Run:
    """One cron invocation at the run-setup seam, with fake clock, state path and browser."""

    def __init__(self, tmp_path, monkeypatch, clock: FakeClock, slate=None) -> None:
        self.slate = slate
        self.path = tmp_path / "etr_cooldown.json"
        self.clock = clock
        self.fetches = 0
        self.html: str | None = SIGN_IN
        self.requests_html: str | None = None  # a usable requests page clears the cooldown; the browser does not
        self.lock_held = False
        monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
        monkeypatch.setattr(etr_provider, "fetch_projections_html", self._fetch)
        real_acquire = etr_provider.acquire_lock
        monkeypatch.setattr(etr_provider, "acquire_lock", lambda path: None if self.lock_held else real_acquire(path))

    def _fetch(self, *_args, **_kwargs):
        self.fetches += 1
        if self.html is None:
            raise TimeoutError("boom")
        return self.html

    def invoke(self, force_update: bool = False):
        cooldown = EtrCooldown(self.path, self.clock, *([self.slate] if self.slate else []))
        decision = cooldown.begin()
        etr = _Etr(self.requests_html)
        svc = services(etr_service=etr, flabs_disabled=True, etr_cooldown=cooldown, etr_decision=decision)
        config = run_config(last_updated_etr=PREVIOUS, force_update=force_update)
        result = setup_mod.check_update_conditions(config, svc, now=FIXED_NOW)
        assert (etr.gets == 0) == (self.requests_html is None)
        return result

    def state(self) -> dict:
        return json.loads(self.path.read_text())


@pytest.fixture
def run(tmp_path, monkeypatch):
    return _Run(tmp_path, monkeypatch, FakeClock())


def _until(run: _Run) -> datetime:
    return datetime.fromisoformat(run.state()["do_not_contact_before"])


def test_failed_fetch_starts_cooldown_and_next_run_skips_all_network(run, caplog) -> None:
    run.invoke()
    assert run.fetches == 1

    run.clock.now = T0 + timedelta(minutes=30)
    caplog.clear()
    with caplog.at_level(logging.INFO):
        _, check = run.invoke(force_update=True)

    assert run.fetches == 1
    assert check.last_updated_on_etr == PREVIOUS
    assert check.etr_changed is False
    skipped = [r.getMessage() for r in caplog.records if "ETR fetch skipped" in r.getMessage()]
    assert skipped and "category=sign_in_required" in skipped[0]
    assert (T0 + timedelta(hours=1)).isoformat() in skipped[0]
    assert not any("ETR fetch failed" in r.getMessage() for r in caplog.records)


def test_cooldown_grows_one_two_four_four(run) -> None:
    for hours in (1, 2, 4, 4):
        run.invoke()
        assert _until(run) - run.clock.now == timedelta(hours=hours)
        run.clock.now = _until(run)
    assert run.fetches == 4


def test_block_page_jumps_to_four_hours(run) -> None:
    run.html = BLOCK
    run.invoke()
    assert _until(run) == T0 + timedelta(hours=4)


def test_resumes_exactly_at_resume_time(run) -> None:
    run.invoke()
    run.clock.now = T0 + timedelta(hours=1) - timedelta(seconds=1)
    run.invoke()
    assert run.fetches == 1
    run.clock.now = T0 + timedelta(hours=1)
    run.invoke()
    assert run.fetches == 2


def test_usable_projections_clear_the_cooldown(run) -> None:
    run.invoke()
    run.clock.now = _until(run)
    run.requests_html = PROJECTION_HTML
    run.invoke()
    state = run.state()
    assert state["failure_count"] == 0
    assert state["do_not_contact_before"] is None


def test_exception_counts_as_failure(run) -> None:
    run.html = None
    run.invoke()
    assert run.state()["last_category"] == "error"


def test_lock_held_skip_is_not_counted(run) -> None:
    run.lock_held = True
    run.invoke()
    state = run.state()
    assert run.fetches == 0
    assert state["failure_count"] == 0
    assert state["do_not_contact_before"] is None


def test_login_is_skipped_while_cooldown_active(monkeypatch, tmp_path) -> None:
    calls: list[str] = []
    monkeypatch.setattr(setup_mod.EtrService, "login", lambda _self: calls.append("login"))
    cooldown_decision = CooldownDecision(False)
    cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", FakeClock())
    setup_mod.login_etr("u", "p", logging.getLogger("t"), cooldown_decision, cooldown, now=lambda: FIXED_NOW)
    assert calls == []
    setup_mod.login_etr("u", "p", logging.getLogger("t"), CooldownDecision(True), cooldown, now=lambda: FIXED_NOW)
    assert calls == ["login"]


def test_try_login_catches_curl_cffi_network_errors(monkeypatch, caplog) -> None:
    service = EtrService("u", "p", now=lambda: FIXED_NOW)
    monkeypatch.setattr(service, "login", _raise_curl_error)

    with caplog.at_level(logging.WARNING):
        assert setup_mod._try_login(service, logging.getLogger("t")) is False

    assert "ETR requests login failed" in caplog.text


def test_curl_cffi_login_error_records_a_login_failure(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(EtrService, "login", lambda _self: _raise_curl_error())
    path = tmp_path / "etr_cooldown.json"
    cooldown = EtrCooldown(path, FakeClock())

    service, decision = setup_mod.login_etr(
        "u", "p", logging.getLogger("t"), CooldownDecision(True), cooldown, now=lambda: FIXED_NOW
    )

    assert service.is_logged_in is False and decision.allowed
    state = json.loads(path.read_text())
    assert state["failure_count"] == 1
    assert state["last_category"] == "requests_login_failed"
    assert state["do_not_contact_before"] is not None


def test_login_429_records_one_hour_and_denies_projection_fetch(monkeypatch, tmp_path) -> None:
    service = EtrService("u", "p", now=lambda: T0)
    monkeypatch.setattr(service, "COOKIE_FILE", str(tmp_path / "cookies.pkl"))
    monkeypatch.setattr(service.session, "get", lambda *_a, **_kw: SimpleNamespace(status_code=429, text=""))
    path = tmp_path / "etr_cooldown.json"
    cooldown = EtrCooldown(path, FakeClock(T0))

    _, decision = setup_mod.login_etr(
        "u",
        "p",
        logging.getLogger("t"),
        cooldown.begin(),
        cooldown,
        now=lambda: T0,
        service_factory=lambda *_a, **_kw: service,
    )

    assert decision == setup_mod.SignInBlocked(False, "rate_limited", T0 + timedelta(hours=1))
    state = json.loads(path.read_text())
    assert state["failure_count"] == 1
    assert state["last_category"] == "rate_limited"


def test_interval_skip_logs_reason_and_next_time_and_force_update_does_not_bypass(run, caplog) -> None:
    run.invoke()
    assert run.fetches == 1
    run.clock.now = T0 + timedelta(minutes=1)
    run.path.write_text(
        json.dumps({**run.state(), "do_not_contact_before": None, "failure_count": 0, "last_category": None})
    )
    caplog.clear()
    with caplog.at_level(logging.INFO):
        run.invoke(force_update=True)
    assert run.fetches == 1
    skipped = [r.getMessage() for r in caplog.records if "ETR fetch skipped" in r.getMessage()]
    assert skipped and "interval has not elapsed" in skipped[0]
    assert datetime.fromisoformat(run.state()["last_attempt_at"]) == T0


def test_unrecorded_outcome_is_logged_as_an_error(run, monkeypatch, caplog) -> None:
    monkeypatch.setattr(EtrCooldown, "record_failure", lambda _self, _category: False)
    with caplog.at_level(logging.ERROR):
        run.invoke()
    assert "could not be recorded" in caplog.text


def test_lock_held_skip_keeps_the_pre_tip_attempt_for_the_slate(tmp_path, monkeypatch) -> None:
    first = T0 + timedelta(minutes=10)
    window = SlateWindow(first_tip=first, last_tip=first + timedelta(hours=4))
    run = _Run(tmp_path, monkeypatch, FakeClock(), lambda _now: window)
    run.invoke()  # an ordinary failed attempt starts a cooldown
    run.clock.now = T0 + timedelta(minutes=2)  # inside the 15 min pre-tip window, cooldown active
    run.lock_held = True
    run.invoke()
    assert run.fetches == 1
    assert run.state()["pre_tip_attempt_slate"] is None

    run.lock_held = False
    run.clock.now = T0 + timedelta(minutes=3)
    run.invoke()
    assert run.fetches == 2
    assert run.state()["pre_tip_attempt_slate"] == window.slate_key
