"""The ETR status file: what NBA checks, skips and due checks report (docs/etr-status.md)."""

import json
import logging
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.pipeline import run_pipeline
from nba_sheet.services import etr_status
from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs, build_browser_snapshot
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.etr_nfl import publish_nfl_projections
from nba_sheet.services.etr_status import EtrStatus
from nba_sheet.services.implementations.etr.browser_login import acquire_lock
from nba_sheet.services.pipeline_types import PipelineSetup
from nba_sheet.services.providers import etr_provider
from nba_sheet.services.slate_window import ScheduleUnavailable, SlateWindow
from tests.browser_snapshot_helpers import CAPTURED_AT, TIPOFFS, etr_opto, etr_table
from tests.etr_helpers import NOT_PUBLISHED, PROJECTION_HTML, SIGN_IN, FakeClock
from tests.pipeline_helpers import DepsFactory
from tests.typed_fixtures import run_config, services

if TYPE_CHECKING:
    from nba_sheet.services.implementations.etr_service import EtrService

pytestmark = pytest.mark.usefixtures("frozen_now")

# 19:00 UTC is 2 PM Eastern: inside the slate window below.
NOW = datetime(2026, 12, 12, 19, 0, tzinfo=UTC)
SLATE = SlateWindow(first_tip=NOW + timedelta(minutes=50), last_tip=NOW + timedelta(hours=4))
ETR_TIME = datetime(2026, 12, 12, 17, 30, 12, tzinfo=UTC)
PAGE = f'<div class="nba-dfs-projections" data-updated-at="2026-12-12T17:30:12+00:00"></div>{PROJECTION_HTML}'
STEP = timedelta(minutes=5)


class _Pi:
    """Cron runs at the run-setup seam: a fake clock, ETR page and state files."""

    def __init__(self, tmp_path, monkeypatch, now=NOW) -> None:
        self.tmp_path = tmp_path
        self.clock = FakeClock(now)
        self.page = PAGE
        self.window: SlateWindow | None = SLATE
        self.lock_held = False
        self.lookups: list[datetime] = []
        self.schedule_down = False
        self.status_path = tmp_path / "etr_status.json"
        monkeypatch.setattr(etr_provider, "fetch_projections_html", lambda *_a, **_k: self.page)
        real_acquire = etr_provider.acquire_lock
        monkeypatch.setattr(etr_provider, "acquire_lock", lambda path: None if self.lock_held else real_acquire(path))

    def slate_window(self, now) -> SlateWindow | None:
        self.lookups.append(now)
        if self.schedule_down:
            raise ScheduleUnavailable("down")
        return self.window

    def cooldown(self) -> EtrCooldown:
        return EtrCooldown(self.tmp_path / "etr_cooldown.json", self.clock, self.slate_window, nba_scheduling=True)

    def services(self, *, logged_in=True, sign_in_block=None):
        cooldown = self.cooldown()
        etr = SimpleNamespace(
            username="u",
            password="p",
            is_logged_in=logged_in,
            terminal_failure=None,
            get=lambda _url: SimpleNamespace(status_code=200, text=self.page, headers={}),
        )
        decision = cooldown.begin()
        if sign_in_block is not None:
            refused = SimpleNamespace(**vars(etr) | {"is_logged_in": False, "login": lambda: None})
            refused.terminal_failure = sign_in_block
            etr, decision = setup_mod.login_etr(
                "u",
                "p",
                logging.getLogger(__name__),
                decision,
                cooldown,
                self.clock,
                lambda *_a, **_k: cast("EtrService", refused),
            )
        return services(
            etr_service=etr,
            flabs_disabled=True,
            etr_cooldown=cooldown,
            etr_decision=decision,
            etr_status=EtrStatus(self.status_path, self.clock),
        )

    def run(self, *, previous=ETR_TIME, **options):
        return setup_mod.check_update_conditions(
            run_config(last_updated_etr=previous),
            self.services(**options),
            now=self.clock(),
            lock_path=str(self.tmp_path / "etr.lock"),
        )

    def entry(self, name="nba") -> dict:
        return json.loads(self.status_path.read_text())["sources"][name]

    def time(self, key, name="nba") -> datetime | None:
        value = self.entry(name)[key]
        return datetime.fromisoformat(value) if value else None


@pytest.fixture
def pi(tmp_path, monkeypatch):
    return _Pi(tmp_path, monkeypatch)


def test_a_check_that_finds_nothing_newer_is_recorded(pi):
    should_run, _ = pi.run()

    assert not should_run
    assert pi.entry() == {
        "checkedAt": NOW.isoformat(),
        "lastResult": "ok",
        "updatedAt": ETR_TIME.isoformat(),
        "checks": "running",
        "nextCheckAt": (NOW + STEP).isoformat(),
        "writtenAt": NOW.isoformat(),
        "overdueAt": (NOW + timedelta(minutes=20)).isoformat(),
        "changedAt": None,
    }


def test_updated_at_is_the_instant_the_snapshot_reports(pi):
    _, check = pi.run(previous=None)

    inputs = BrowserSnapshotInputs(etr_table(), etr_opto(), check.last_updated_on_etr, TIPOFFS, CAPTURED_AT)
    snapshot = build_browser_snapshot(inputs)

    assert snapshot is not None
    assert datetime.fromisoformat(snapshot["source"]["updatedAt"]) == pi.time("updatedAt")


def test_a_page_without_a_time_is_checked_but_has_no_updated_at(pi):
    pi.page = PROJECTION_HTML

    pi.run()

    assert (pi.entry()["lastResult"], pi.entry()["updatedAt"]) == ("ok", None)


def test_a_failure_moves_neither_the_check_nor_the_etr_time(pi):
    pi.run()
    pi.clock.now += STEP
    pi.page = SIGN_IN

    pi.run()

    entry = pi.entry()
    assert (entry["lastResult"], entry["checks"]) == ("failed", "paused")
    assert (pi.time("checkedAt"), pi.time("updatedAt"), pi.time("writtenAt")) == (NOW, ETR_TIME, NOW + STEP)
    assert pi.time("nextCheckAt") == SLATE.first_tip - timedelta(minutes=15)  # the pre-tip attempt


@pytest.mark.parametrize("category", ["account_blocked", "rate_limited"])
def test_a_block_at_sign_in_is_a_failed_check(pi, category):
    pi.run()
    pi.clock.now += STEP

    pi.run(sign_in_block=category)

    assert (pi.entry()["lastResult"], pi.entry()["checks"]) == ("failed", "paused")
    assert (pi.time("checkedAt"), pi.time("writtenAt")) == (NOW, NOW + STEP)

    pi.clock.now += STEP
    pi.run()  # held by the cooldown: a skip, which keeps the verdict

    assert (pi.entry()["lastResult"], pi.time("checkedAt")) == ("failed", NOW)


@pytest.mark.parametrize("sign_in_block", [None, "rate_limited"], ids=["signed in", "blocked sign-in"])
@pytest.mark.parametrize("day", ["slate", "off-day", "schedule down"])
def test_reporting_adds_no_schedule_lookup(pi, day, sign_in_block):
    pi.schedule_down = day == "schedule down"
    pi.window = SLATE if day == "slate" else None

    pi.run(sign_in_block=sign_in_block)

    assert pi.lookups == [NOW]


def test_a_held_status_lock_skips_the_write(pi, caplog, monkeypatch):
    monkeypatch.setattr(etr_status, "LOCK_WAIT_SECONDS", 0)
    caplog.set_level(logging.ERROR)
    held = acquire_lock(str(pi.status_path.with_suffix(".lock")))

    should_run, _ = pi.run(previous=None)
    assert held is not None
    held.close()

    assert should_run
    assert not pi.status_path.exists()
    assert f"ETR_STATUS_WRITE_SKIPPED reason=lock_held path={pi.status_path}" in caplog.messages


def test_a_cooldown_skip_keeps_the_failure_and_the_last_check(pi):
    pi.run()
    pi.clock.now += STEP
    pi.page = SIGN_IN
    pi.run()
    pi.clock.now += STEP

    pi.run()

    assert (pi.entry()["lastResult"], pi.entry()["checks"]) == ("failed", "paused")
    assert (pi.time("checkedAt"), pi.time("writtenAt")) == (NOW, NOW + 2 * STEP)


def test_before_release_checks_are_closed_until_then(pi):
    pi.clock.now = datetime(2026, 12, 12, 13, 0, tzinfo=UTC)  # 8 AM Eastern

    pi.run()

    assert (pi.entry()["checks"], pi.entry()["checkedAt"], pi.entry()["lastResult"]) == ("closed", None, None)
    assert pi.time("nextCheckAt") == datetime(2026, 12, 12, 17, 0, tzinfo=UTC)  # noon Eastern


def test_overdue_at_keeps_moving_through_a_closed_night(pi):
    pi.clock.now = SLATE.last_tip - STEP
    pi.run()
    checked_at = pi.clock()

    for hour in range(12):  # past midnight and on to the next morning
        pi.clock.now = SLATE.last_tip + timedelta(hours=hour)
        pi.window = SLATE if hour < 7 else SlateWindow(SLATE.first_tip + timedelta(1), SLATE.last_tip + timedelta(1))

        pi.run()

        assert pi.entry()["checks"] == "closed"
        assert pi.time("overdueAt") == pi.clock() + timedelta(minutes=20)
        assert pi.time("checkedAt") == checked_at
        next_check = pi.time("nextCheckAt")
        assert next_check is None or next_check > pi.clock()


def test_after_the_last_tip_the_next_check_is_unknown(pi):
    pi.clock.now = SLATE.last_tip

    pi.run()

    assert (pi.entry()["checks"], pi.entry()["nextCheckAt"]) == ("closed", None)


def test_a_due_check_that_never_happens_goes_overdue(pi):
    pi.run()
    due = NOW + STEP
    pi.lock_held = True
    pi.page = SIGN_IN

    for runs in range(1, 7):
        pi.clock.now = NOW + runs * STEP
        pi.run(logged_in=False)  # only the browser could check, and another run holds its lock

    entry = pi.entry()
    assert (entry["checks"], entry["lastResult"]) == ("running", "ok")
    assert (pi.time("nextCheckAt"), pi.time("overdueAt")) == (due, due + timedelta(minutes=20))
    assert pi.time("overdueAt") < pi.clock()


def test_a_healthy_run_is_never_past_overdue(pi):
    for runs in range(12):
        pi.clock.now = NOW - timedelta(hours=1) + runs * STEP
        pi.run()

        assert pi.time("overdueAt") == pi.clock() + timedelta(minutes=20)


def test_the_browser_reaching_the_unpublished_page_counts_as_a_check(pi):
    pi.page = NOT_PUBLISHED

    pi.run(logged_in=False)

    assert (pi.entry()["lastResult"], pi.entry()["updatedAt"]) == ("ok", None)


def test_a_run_that_exits_early_reports_every_source(pi):
    factory = DepsFactory()
    svc = pi.services()
    setup = PipelineSetup(config=run_config(last_updated_etr=ETR_TIME), services=svc)
    deps = factory.deps(
        setup_services_and_config=lambda _force: setup,
        check_update_conditions=lambda config, s, now: setup_mod.check_update_conditions(
            config, s, now, lock_path=str(pi.tmp_path / "etr.lock")
        ),
        write_nfl_projections=publish_nfl_projections,
        clock=pi.clock,
    )

    run_pipeline(deps, force_update=False, last_updated_file="unused.json")

    assert "write_etr" not in factory.rec.names()
    sources = json.loads(pi.status_path.read_text())["sources"]
    assert sorted(sources) == ["main", "mini", "nba", "showdown"]
    assert {entry["writtenAt"] for entry in sources.values()} == {NOW.isoformat()}


def test_a_status_that_cannot_be_written_leaves_the_run_alone(pi, caplog):
    pi.status_path.mkdir()
    caplog.set_level(logging.ERROR)

    should_run, _ = pi.run(previous=None)

    assert should_run
    assert "ETR_STATUS_WRITE_FAILED" in caplog.text


def test_an_unreadable_status_file_is_replaced(pi):
    pi.status_path.write_text("not json")

    pi.run()

    assert pi.time("checkedAt") == NOW
