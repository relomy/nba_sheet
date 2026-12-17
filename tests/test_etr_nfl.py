import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any, cast

import pytest

from nba_sheet.pipeline import run_pipeline
from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_nfl import ETR_NFL_PROJECTIONS_URL, is_nfl_season
from nba_sheet.services.implementations.etr import browser_login
from nba_sheet.services.implementations.etr.browser_login import (
    ACCOUNT_URL,
    NflCapture,
    _load_projections,
)
from nba_sheet.services.providers.etr_provider import ETR_PROJECTIONS_URL
from nba_sheet.services.sheet_config import SheetNames
from tests.pipeline_helpers import DepsFactory
from tests.test_etr_browser_login import _FakePage

pytestmark = pytest.mark.usefixtures("frozen_now")

NFL_HTML = """
<script>{"players":[{"name":"QB One","team":"KC","DK Position":"QB",
    "DK Salary":7000,"fpts":21.5,"isDefault":true}]}</script>
"""
BLOCK = "<p>We’ve noticed unusually high activity on this account. Please try again later.</p>"


class _RecordingPage(_FakePage):
    def __init__(self, *, blocked_url: str | None = None, fail_url: str | None = None) -> None:
        super().__init__()
        self.visited: list[str] = []
        self.blocked_url = blocked_url
        self.fail_url = fail_url

    def goto(self, url: str, wait_until: str | None = None) -> None:
        if url == self.fail_url:
            raise browser_login.PlaywrightError("net::ERR_TIMED_OUT")
        self.visited.append(url)
        super().goto(url, wait_until)

    def content(self) -> str:
        if self.url == self.blocked_url:
            return BLOCK
        return "You are logged in to" if self.url == ACCOUNT_URL else super().content()


def _load(page: _RecordingPage, capture: NflCapture) -> str:
    return _load_projections(
        cast(Any, page), "u", "p", ETR_PROJECTIONS_URL, nfl_url=ETR_NFL_PROJECTIONS_URL, nfl_capture=capture
    )


def test_nfl_page_loads_after_nba_page_in_the_same_session_without_second_login() -> None:
    page = _RecordingPage()
    capture = NflCapture()

    html = _load(page, capture)

    assert page.visited == [ACCOUNT_URL, ETR_PROJECTIONS_URL, ETR_NFL_PROJECTIONS_URL]
    assert page.filled == {}
    assert str(ETR_PROJECTIONS_URL) in html
    assert capture.html is not None and ETR_NFL_PROJECTIONS_URL in capture.html
    assert capture.failure is None


def test_blocked_nfl_page_keeps_nba_html_and_records_category() -> None:
    page = _RecordingPage(blocked_url=ETR_NFL_PROJECTIONS_URL)
    capture = NflCapture()

    html = _load(page, capture)

    assert ETR_PROJECTIONS_URL in html
    assert capture.html is None
    assert capture.failure == "account_blocked"


def test_nfl_navigation_error_keeps_nba_html_and_records_category() -> None:
    page = _RecordingPage(fail_url=ETR_NFL_PROJECTIONS_URL)
    capture = NflCapture()

    html = _load(page, capture)

    assert ETR_PROJECTIONS_URL in html
    assert capture.failure == "error"


def test_no_nfl_page_is_loaded_without_a_url() -> None:
    page = _RecordingPage()

    _load_projections(cast(Any, page), "u", "p", ETR_PROJECTIONS_URL)

    assert ETR_NFL_PROJECTIONS_URL not in page.visited


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (datetime(2026, 9, 10, tzinfo=UTC), True),
        (datetime(2026, 12, 17, tzinfo=UTC), True),
        (datetime(2027, 1, 20, tzinfo=UTC), True),
        (datetime(2027, 2, 14, tzinfo=UTC), True),
        (datetime(2027, 2, 20, tzinfo=UTC), False),
        (datetime(2026, 6, 1, tzinfo=UTC), False),
        (datetime(2026, 8, 31, tzinfo=UTC), False),
    ],
)
def test_is_nfl_season(when: datetime, expected: bool) -> None:
    assert is_nfl_season(when) is expected


class _Sheet:
    def __init__(self, fail_on: str | None = None) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.fail_on = fail_on

    def clear_sheet_range(self, cell_range: str, sheet_name: str | None = None) -> None:
        self.calls.append(("clear", sheet_name))
        if self.fail_on == "clear":
            raise OSError("sheets down")

    def write_values_to_sheet_range(self, values: Any, cell_range: str, sheet_name: str | None = None) -> None:
        self.calls.append(("write", (sheet_name, values)))
        if self.fail_on == "write":
            raise OSError("sheets down")

    def add_last_updated_timestamp(self, sheet_name: str | None = None, cell: str = "A1") -> None:
        self.calls.append(("stamp", sheet_name))


def _check(html: str | None, failure: str | None = None) -> Any:
    return SimpleNamespace(nfl_html=html, nfl_failure=failure)


def test_nfl_projections_are_written_to_their_own_tab() -> None:
    sheet = _Sheet()

    etr_nfl.publish_nfl_projections(cast(Any, sheet), _check(NFL_HTML), datetime(2026, 12, 17, tzinfo=UTC))

    writes = [c for c in sheet.calls if c[0] == "write"]
    assert writes and writes[0][1][0] == SheetNames.ETR_NFL_PROJECTIONS
    assert "QB One" in [cell for row in writes[0][1][1] for cell in row]


def test_off_season_skip_logs_one_line_and_touches_nothing(caplog: pytest.LogCaptureFixture) -> None:
    sheet = _Sheet()
    off = datetime(2026, 6, 1, tzinfo=UTC)

    with caplog.at_level(logging.INFO):
        etr_nfl.publish_nfl_projections(cast(Any, sheet), _check(None), off)

    assert sheet.calls == []
    assert [r.getMessage() for r in caplog.records if "off-season" in r.getMessage()] == [
        "ETR NFL fetch skipped: off-season."
    ]


@pytest.mark.parametrize(
    ("html", "failure", "fail_on", "step"),
    [
        (None, "account_blocked", None, "download"),
        (None, None, None, "download"),
        ("<html>nothing</html>", None, None, "parse"),
        (NFL_HTML, None, "clear", "write"),
        (NFL_HTML, None, "write", "write"),
    ],
)
def test_nfl_failure_is_caught_and_logged_with_its_step(
    caplog: pytest.LogCaptureFixture, html: str | None, failure: str | None, fail_on: str | None, step: str
) -> None:
    sheet = _Sheet(fail_on)
    in_season = datetime(2026, 12, 17, tzinfo=UTC)

    with caplog.at_level(logging.INFO):
        etr_nfl.publish_nfl_projections(cast(Any, sheet), _check(html, failure), in_season)

    assert any(f"ETR NFL fetch failed: step={step}" in r.getMessage() for r in caplog.records)


def test_pipeline_writes_nba_before_nfl_and_nfl_error_does_not_fail_run() -> None:
    f = DepsFactory()

    def boom(*_a: Any) -> None:
        f.rec.record("nfl")
        raise RuntimeError("nfl exploded")

    run_pipeline(f.deps(write_nfl_projections=boom), force_update=True, last_updated_file="x.json")

    names = f.rec.names()
    assert names.index("nfl") > names.index("write_last")
    assert names.index("nfl") > names.index("final_out")
    assert names.index("nfl") > names.index("write_etr")


def _browser_check(tmp_path: Any, monkeypatch: pytest.MonkeyPatch, now: datetime) -> tuple[Any, dict[str, Any]]:
    import nba_sheet.services.run_setup as setup_mod
    from nba_sheet.services.providers import etr_provider
    from tests.etr_helpers import PROJECTION_HTML
    from tests.typed_fixtures import run_config, services

    seen: dict[str, Any] = {}

    def fake_fetch(*_a: Any, nfl_url: str | None = None, nfl_capture: NflCapture | None = None, **_kw: Any) -> str:
        seen["nfl_url"] = nfl_url
        if nfl_capture is not None and nfl_url is not None:
            nfl_capture.html = NFL_HTML
        return PROJECTION_HTML

    monkeypatch.setattr(etr_provider, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(etr_provider, "fetch_projections_html", fake_fetch)
    etr = SimpleNamespace(username="u", password="p", is_logged_in=False)
    svc = services(etr_service=etr, flabs_disabled=True)
    _proceed, check = setup_mod.check_update_conditions(run_config(force_update=True), svc, now=now)
    return check, seen


def test_in_season_browser_run_passes_nfl_url_and_hands_the_capture_to_the_update_check(
    tmp_path: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    check, seen = _browser_check(tmp_path, monkeypatch, datetime(2026, 12, 17, tzinfo=UTC))

    assert seen["nfl_url"] == ETR_NFL_PROJECTIONS_URL
    assert check.nfl_html == NFL_HTML


def test_off_season_browser_run_does_not_ask_for_the_nfl_page(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    check, seen = _browser_check(tmp_path, monkeypatch, datetime(2026, 6, 1, tzinfo=UTC))

    assert seen["nfl_url"] is None
    assert check.nfl_html is None
