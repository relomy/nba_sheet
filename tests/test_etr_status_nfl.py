"""The ETR status file's NFL entries (docs/etr-status.md)."""

import json
from datetime import datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet import config
from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.etr_status import EtrStatus
from nba_sheet.services.nfl_dashboard import build_nfl_file
from nba_sheet.services.nfl_saved import load_nfl_rows
from tests.etr_helpers import NOT_PUBLISHED, FakeClock
from tests.etr_nfl_helpers import HTML, NOW, SHOWDOWN_HTML, SHOWDOWN_NOW, mini_list, mini_row

EASTERN = ZoneInfo("America/New_York")
MINI_NOW = datetime(2026, 12, 26, 15, 31, tzinfo=EASTERN)


class _Nfl:
    def __init__(self, nfl_state, tmp_path, now) -> None:
        self.state = nfl_state
        self.clock = FakeClock(now)
        self.path = tmp_path / "etr_status.json"
        self.cooldown = EtrCooldown(nfl_state.cooldown_path, self.clock)
        self.sheet = Mock()
        self.sheet.get_values_from_range.return_value = []

    def run(self, html="", **etr_overrides):
        etr = Mock()
        etr.configure_mock(**{"is_logged_in": True, "terminal_failure": None, "sign_in_counted": True} | etr_overrides)
        etr.get.return_value = Mock(text=html, status_code=200, url="https://establishtherun.com/x/")
        services = Mock(etr_service=etr, etr_cooldown=self.cooldown, sheet=self.sheet)
        services.etr_status = EtrStatus(self.path, self.clock)
        etr_nfl.publish_nfl_projections(services, self.clock(), state=self.state)

    def entry(self, name) -> dict:
        return json.loads(self.path.read_text())["sources"][name]

    def time(self, name, key) -> datetime | None:
        value = self.entry(name)[key]
        return datetime.fromisoformat(value) if value else None

    def file_time(self, source) -> datetime:
        built = build_nfl_file(load_nfl_rows(config.nfl_saved_path(source), source))
        return datetime.fromisoformat(json.loads(built)["time"])


@pytest.fixture
def nfl(nfl_state, tmp_path):
    return lambda now: _Nfl(nfl_state, tmp_path, now)


def test_main_check_reports_etr_time_as_the_file_has_it(nfl):
    pi = nfl(NOW)

    pi.run(HTML)

    entry = pi.entry("main")
    assert (entry["lastResult"], entry["checks"]) == ("ok", "closed")
    assert pi.time("main", "checkedAt") == NOW
    assert pi.time("main", "updatedAt") == pi.file_time("Main")
    assert pi.time("main", "nextCheckAt") == NOW.replace(hour=12)  # Saturday's next Main window
    assert pi.time("main", "overdueAt") == NOW + timedelta(minutes=20)


def test_mini_updated_at_is_the_files_latest_list_time(nfl):
    pi = nfl(MINI_NOW)
    pi.state.claim_window("2026-12-26T15:00:00-05:00", "Main")
    rows = [mini_row("A", "KC", "DEN"), mini_row("B", "DEN", "KC")]
    html = mini_list(
        "DraftKings NFL DFS Projections - Early Only", rows, dataset_id=1, updated="2026-12-26T18:00:00+00:00"
    ) + mini_list("DraftKings NFL DFS Projections - Saturday", rows, dataset_id=2)

    pi.run(html)

    assert pi.time("mini", "updatedAt") == pi.file_time("Mini")
    assert pi.time("mini", "updatedAt") == datetime.fromisoformat("2026-12-26T18:48:05+00:00")


def test_showdown_changed_at_is_the_file_time_and_an_unchanged_check_keeps_it(nfl):
    pi = nfl(SHOWDOWN_NOW)
    pi.run(SHOWDOWN_HTML)
    assert pi.time("showdown", "changedAt") == SHOWDOWN_NOW == pi.file_time("Showdown")
    assert pi.entry("showdown")["updatedAt"] is None
    digest = pi.sheet.write_values_to_sheet_range.call_args_list[-1].args[0][0][3]
    pi.sheet.get_values_from_range.return_value = [["Fetched At (UTC)", pi.entry("showdown")["changedAt"], "", digest]]
    pi.clock.now = SHOWDOWN_NOW + timedelta(minutes=30)  # the 8 PM window

    pi.run(SHOWDOWN_HTML)

    assert pi.time("showdown", "checkedAt") == pi.clock()
    assert pi.time("showdown", "changedAt") == SHOWDOWN_NOW


def test_an_unposted_page_is_a_check(nfl):
    pi = nfl(NOW)

    pi.run(NOT_PUBLISHED)

    assert (pi.entry("main")["lastResult"], pi.entry("main")["updatedAt"]) == ("ok", None)


@pytest.mark.parametrize(
    ("html", "etr"),
    [
        ("<form action='/wp-login.php'><input id='user_login'></form>", {}),
        ("", {"is_logged_in": False, "login_attempted": False}),
    ],
    ids=["no projections", "sign-in fails"],
)
def test_a_failed_attempt_is_not_a_check(nfl, html, etr):
    pi = nfl(NOW)

    pi.run(html, **etr)

    assert (pi.entry("main")["lastResult"], pi.entry("main")["checkedAt"]) == ("failed", None)


def test_an_attempt_that_raises_is_not_a_check(nfl):
    pi = nfl(NOW)

    with pytest.raises(ValueError, match="NFL Main"):
        pi.run("<div class='dk-weekly-projections' data-id='2' data-updated-at='2026-12-18T00:36:57+00:00'></div>")

    assert (pi.entry("main")["lastResult"], pi.entry("main")["checkedAt"]) == ("failed", None)


def test_a_cooldown_pauses_every_source_until_the_first_window_after_it(nfl):
    pi = nfl(NOW)
    pi.cooldown.record_independent_failure("rate_limited")

    pi.run(HTML)

    entry = pi.entry("main")
    assert (entry["checks"], entry["lastResult"], entry["checkedAt"]) == ("paused", None, None)
    assert pi.time("main", "nextCheckAt") == NOW.replace(hour=12)  # the hold ends at 11:00; the next window


def test_off_season_stays_closed_until_september_and_keeps_being_written(nfl):
    summer = datetime(2026, 6, 1, 12, tzinfo=EASTERN)
    pi = nfl(summer)

    first_windows = {
        "main": datetime(2026, 9, 1, 10, tzinfo=EASTERN),
        "mini": datetime(2026, 9, 5, 15, 30, tzinfo=EASTERN),
        "showdown": datetime(2026, 9, 1, 11, tzinfo=EASTERN),
    }

    for day in range(3):
        pi.clock.now = summer + timedelta(days=day)
        pi.run()

        for name, first in first_windows.items():
            assert pi.entry(name)["checks"] == "closed"
            assert pi.time(name, "overdueAt") == pi.clock() + timedelta(minutes=20)
            assert pi.time(name, "nextCheckAt") == first


def test_an_open_window_that_is_never_checked_goes_overdue(nfl):
    pi = nfl(NOW)
    lock = pi.state.attempt_lock()

    for runs in range(6):
        pi.clock.now = NOW + timedelta(minutes=5 * runs)
        pi.run(HTML)
    lock.close()

    assert pi.entry("main")["checks"] == "running"
    assert pi.time("main", "overdueAt") == NOW + timedelta(minutes=20)
