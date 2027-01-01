"""A Pi running the pipeline again and again, for changes to locked and ignored players.

The setup, the ETR check with its interval and cooldown, the ETR fetch and cache, and the last-updated
file are the real ones. ETR, FantasyLabs, the Sheet and the solver are fakes.
"""

import os
from datetime import UTC, datetime, timedelta
from functools import partial
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

from curl_cffi import requests as curl_requests

from nba_sheet import config as app_config
from nba_sheet.pipeline import run_pipeline
from nba_sheet.services import data_fetch, file_handler, player_deltas_service, run_setup
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.metrics import ETR, FL
from nba_sheet.services.slate_window import SlateWindow
from tests.clock_lock import fixed_clock
from tests.etr_helpers import PROJECTION_HTML, FakeEtrControl
from tests.lineup_notification_helpers import FixedClock
from tests.pipeline_helpers import DepsFactory

_EASTERN = ZoneInfo("America/New_York")
START = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)  # 6 PM Eastern
# Games late enough that the tests run before the Slate window, where ETR is contacted every 15 minutes.
SLATE = SlateWindow(first_tip=START + timedelta(hours=4), last_tip=START + timedelta(hours=5))
PAGE = f'<div class="nba-dfs-projections" data-updated-at="2026-12-12T21:00:00+00:00"></div>{PROJECTION_HTML}'


def minutes(count: int) -> datetime:
    return START + timedelta(minutes=count)


def slate_for(now: datetime) -> SlateWindow:
    """``SLATE``, moved to ``now``'s Eastern date."""
    days = timedelta(days=(now.astimezone(_EASTERN).date() - START.astimezone(_EASTERN).date()).days)
    return SlateWindow(first_tip=SLATE.first_tip + days, last_tip=SLATE.last_tip + days)


def _no_network(*_args: Any, **_kwargs: Any) -> None:
    raise AssertionError("a test made a real request")


class _Sheet:
    def __init__(self) -> None:
        self.required: list[str] = []
        self.ignored: list[str] = []

    def get_required_players(self) -> list[str]:
        return list(self.required)

    def get_ignored_players(self) -> list[str]:
        return list(self.ignored)


class Pi:
    def __init__(self, tmp_path, monkeypatch) -> None:
        self.sheet = _Sheet()
        self.etr = FakeEtrControl()
        self.etr.login_ok = True
        self.etr.page = PAGE
        self.flabs_at = START - timedelta(hours=2)
        self.solvable = True
        self.solves: list[list[str]] = []
        """The ignored players of each ETR solve."""
        self.runs: list[str] = []
        """What the latest run did, as ``DepsFactory`` records it."""
        self.factory = DepsFactory()
        self._lock_path = str(tmp_path / "browser.lock")
        self._cache = tmp_path / "etr_player_data.json"
        self.last_updated = tmp_path / "last_updated.json"
        self._fake_outside_world(monkeypatch)

    def _fake_outside_world(self, monkeypatch) -> None:
        config = {"etr_username": "u", "etr_password": "p", "spreadsheet_id": "s", "discord_webhook": "hook"}
        config |= {"flabs_username": "u", "flabs_password": "p"}
        monkeypatch.setattr(run_setup, "load_config", lambda: config)
        monkeypatch.setattr(run_setup, "build_dfs_sheet_service", lambda spreadsheet_id, now: self.sheet)
        monkeypatch.setattr(run_setup, "WebhookSender", lambda *_a, **_k: SimpleNamespace(send_message=print))
        service = self.etr.service_class()
        monkeypatch.setattr(run_setup, "EtrService", service)
        # login_etr binds the real class as a default argument, so it needs the fake passed in too.
        monkeypatch.setattr(run_setup, "login_etr", partial(run_setup.login_etr, service_factory=service))
        monkeypatch.setattr(curl_requests.Session, "request", _no_network)
        monkeypatch.setattr(run_setup, "production_slate_window", slate_for)
        flabs = SimpleNamespace(login=lambda: None, is_logged_in=True, session=None)
        monkeypatch.setattr(run_setup, "FlabsService", lambda *_a, **_k: flabs)
        monkeypatch.setattr(run_setup, "FlabsProvider", lambda *_a: SimpleNamespace(check_update=self._flabs_update))
        monkeypatch.setattr(run_setup, "LAST_UPDATED_FILE", str(self.last_updated))
        monkeypatch.setattr(data_fetch, "ETR_CACHE_FILE", str(self._cache))
        monkeypatch.setattr(player_deltas_service, "ETR_PLAYER_DATA_FILE", str(self._cache))

    def _flabs_update(self, previous_updated_at: datetime | None, now: datetime) -> SimpleNamespace:
        changed = previous_updated_at is None or self.flabs_at > previous_updated_at
        return SimpleNamespace(metadata={}, updated_at=self.flabs_at, changed=changed)

    def _optimize(self, _data, _combined, _flabs, etr_data_available, config, _tips, _matchups):
        lineup: Any = {"Lineup": [], "Total Salary": 0}
        optimal: Any = {FL.key: lineup}
        if etr_data_available:
            self.solves.append(config.ignored_players)
            if self.solvable:
                optimal[ETR.key] = lineup
        return optimal, None

    def publish(self, when: datetime) -> None:
        """ETR posts newer projections."""
        self.etr.page = PAGE.replace("2026-12-12T21:00:00+00:00", when.isoformat(timespec="seconds"))

    def start_cooldown(self, when: datetime) -> None:
        EtrCooldown(app_config.etr_cooldown_path(), lambda: when).record_failure("error")

    def age_cache(self, when: datetime) -> None:
        """Date the cached ETR table, as if a run had written it at ``when``."""
        os.utime(self._cache, (when.timestamp(), when.timestamp()))

    def break_cache(self, when: datetime) -> None:
        """Leave half a file, as a process that died while writing would."""
        self._cache.write_text('{"Player A": {', encoding="utf-8")
        self.age_cache(when)

    def run(self, when: datetime, *, force_update: bool = False, **overrides: Any) -> None:
        self.factory.rec.calls.clear()
        self.factory.flabs_updated = self.flabs_at
        written = self._cache.stat().st_mtime_ns if self._cache.exists() else None
        fakes: dict[str, Any] = {
            "setup_services_and_config": run_setup.setup_services_and_config,
            "check_update_conditions": partial(
                run_setup.check_update_conditions, fetch_html=lambda *_a: "", lock_path=self._lock_path
            ),
            "fetch_etr_data": data_fetch.fetch_etr_data,
            "optimize_lineups": self._optimize,
            "write_last_updated": file_handler.write_last_updated,
            "clock": FixedClock(when),
        }
        with fixed_clock(when):
            deps = self.factory.deps(**{**fakes, **overrides})
            run_pipeline(deps, force_update=force_update, last_updated_file=str(self.last_updated))
        self.runs = self.factory.rec.names()
        # The cache rule reads the file's age, so a cache this run wrote is dated by the run.
        if self._cache.exists() and self._cache.stat().st_mtime_ns != written:
            self.age_cache(when)
