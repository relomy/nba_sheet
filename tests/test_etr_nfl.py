from contextlib import contextmanager
from datetime import datetime
from io import StringIO
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.pipeline import run_pipeline
from nba_sheet.services import etr_nfl
from tests.pipeline_helpers import DepsFactory

ET = ZoneInfo("America/New_York")
STAMP = "Thu, Dec 17, 2026 07:37PM EST"
MAIN_CSV = etr_nfl.MAIN.csv_headers + '\n"One, QB",QB,KC,DEN,"$8,800",22.5,ignored,14.4,15.2%,12,30,1\n'
SHOWDOWN_CSV = (
    etr_nfl.SHOWDOWN.csv_headers + '\nOne,QB,KC,"$8,800",22.5,30,14.4%,5.1,"$13,200",33.75,DK,KC-DEN\n'
    "Two,QB,DEN,8000,20,28,12,4,12000,30,DraftKings,DEN-LV\n"
    "Three,QB,LV,8000,20,28,12,4,12000,30,FD,DEN-LV\n"
)


@pytest.mark.parametrize(
    ("day", "hour", "minute", "due"),
    [
        (14, 20, 0, True),
        (15, 19, 0, False),
        (16, 10, 0, True),
        (17, 19, 4, True),
        (17, 19, 5, False),
        (18, 10, 0, True),
        (19, 15, 0, True),
        (20, 8, 0, True),
        (20, 12, 45, True),
        (20, 15, 45, True),
        (20, 15, 44, False),
        (20, 20, 0, True),
    ],
)
def test_window(day, hour, minute, due):
    now = datetime(2026, 12, day, hour, minute, tzinfo=ET)
    assert any(etr_nfl.nfl_window(now, source) for source in etr_nfl.SOURCES) is due


def test_no_offseason_window():
    assert etr_nfl.nfl_window(datetime(2026, 6, 18, 10, tzinfo=ET), etr_nfl.MAIN) is None


def test_source_routing():
    monday = datetime(2026, 12, 14, 10, tzinfo=ET)
    assert etr_nfl.nfl_window(monday, etr_nfl.MAIN) is None
    assert etr_nfl.nfl_window(monday, etr_nfl.SHOWDOWN)
    saturday = datetime(2026, 12, 19, 20, tzinfo=ET)
    assert etr_nfl.nfl_window(saturday, etr_nfl.SHOWDOWN) is None


def test_transform_showdown_filters_site_and_keeps_all_dk_slates():
    headers, first, second = etr_nfl.transform_nfl_csv(StringIO(SHOWDOWN_CSV), etr_nfl.SHOWDOWN)
    assert headers == [
        "Player",
        "Pos",
        "Team",
        "Slate",
        "Salary",
        "DK Proj",
        "PTS/$1k",
        "Ceiling",
        "Total Own%",
        "CPT Own%",
        "CPT Salary",
        "CPT Proj",
    ]
    assert first == ["One", "QB", "KC", "KC-DEN", "$8,800", "22.5", "2.56", "30", "14.4%", "5.1%", "$13,200", "33.75"]
    assert second[3] == "DEN-LV"


@pytest.mark.parametrize("source", etr_nfl.SOURCES)
def test_timestamp_matches_concatenated_playwright_text(source):
    text = f"{source.title}{STAMP}Hide filtersDownload CSV"
    assert etr_nfl._TIMESTAMP.findall(text) == [STAMP]


@pytest.mark.parametrize("migrate", [True, False])
def test_same_timestamp_checks_destination_schema(migrate):
    from unittest.mock import MagicMock

    download = MagicMock()
    download.__enter__.return_value.value.path.return_value.open.return_value = StringIO(MAIN_CSV)
    page = Mock()
    page.content.return_value = etr_nfl.MAIN.title
    section = page.get_by_text.return_value.locator.return_value
    section.filter.return_value.inner_text.return_value = STAMP
    page.expect_download.return_value = download
    sheet = Mock()
    header = [
        "Player",
        "Pos",
        "Team",
        "Opp",
        "Salary",
        "DK Proj",
        "PTS/$1k",
        "Floor",
        "Ceiling",
        "Small Own%",
        "Large Own%",
    ]
    sheet.get_values_from_range.side_effect = [[["Last Updated", STAMP]], [["Player", "Pos"]] if migrate else [header]]

    etr_nfl._publish_page(page, sheet, etr_nfl.MAIN)

    if migrate:
        body, stamp = sheet.write_values_to_sheet_range.call_args_list
        assert body.args == (
            [header, ["One, QB", "QB", "KC", "DEN", "$8,800", "22.5", "2.56", "12", "30", "14.4%", "15.2%"]],
            "A3",
        )
        assert stamp.args == ([["Last Updated", STAMP]], "A1:B1")
        assert stamp.kwargs == {"sheet_name": "ETR NFL Projections"}
        page.get_by_text.assert_called_once_with(etr_nfl.MAIN.title, exact=True)
        section.get_by_text.assert_called_once_with("Download CSV", exact=True)
    else:
        page.expect_download.assert_not_called()
        sheet.clear_sheet_range.assert_not_called()
        sheet.write_values_to_sheet_range.assert_not_called()


def test_only_one_browser_attempt_survives_restart(tmp_path, monkeypatch):
    from nba_sheet.services.etr_cooldown import EtrCooldown

    def clock():
        return datetime(2026, 12, 17, 19, tzinfo=ET)

    state = tmp_path / "etr.json"
    page = Mock()
    visit = Mock(side_effect=etr_nfl.browser_login.PlaywrightError("timeout"))

    @contextmanager
    def browser(*_args):
        visit()
        yield page

    monkeypatch.setattr(etr_nfl.config, "etr_cooldown_path", lambda: state)
    monkeypatch.setattr(etr_nfl.browser_login, "LOCK_PATH", str(tmp_path / "browser.lock"))
    monkeypatch.setattr(etr_nfl.browser_login, "authenticated_browser_page", browser)

    for _ in range(2):
        services = Mock(etr_cooldown=EtrCooldown(state, clock))
        etr_nfl.publish_nfl_projections(services, clock())
        # Reset cooldown separately so this exercises the persisted window marker.
        state.unlink(missing_ok=True)

    visit.assert_called_once()


def test_active_shared_hold_skips_entire_nfl_window(tmp_path, monkeypatch):
    state = tmp_path / "etr.json"
    browser = Mock()
    monkeypatch.setattr(etr_nfl.config, "etr_cooldown_path", lambda: state)
    monkeypatch.setattr(etr_nfl.browser_login, "LOCK_PATH", str(tmp_path / "browser.lock"))
    monkeypatch.setattr(etr_nfl.browser_login, "authenticated_browser_page", browser)
    services = Mock()
    services.etr_cooldown.contact_hold_active.side_effect = [True, False]

    etr_nfl.publish_nfl_projections(services, datetime(2026, 12, 17, 19, tzinfo=ET))
    etr_nfl.publish_nfl_projections(services, datetime(2026, 12, 17, 19, 4, tzinfo=ET))

    browser.assert_not_called()
    services.sheet.get_values_from_range.assert_not_called()


def test_pipeline_writes_nba_before_nfl_and_nfl_error_does_not_fail_run():
    f = DepsFactory()

    def boom(*_args):
        f.rec.record("nfl")
        raise RuntimeError("nfl exploded")

    run_pipeline(f.deps(write_nfl_projections=boom), force_update=True, last_updated_file="x.json")

    names = f.rec.names()
    assert names.index("nfl") > names.index("write_etr")
    assert names.index("nfl") > names.index("write_last")


def test_pipeline_runs_nfl_when_nba_has_no_updates():
    f = DepsFactory()
    nfl = Mock()
    deps = f.deps(write_nfl_projections=nfl)
    check = deps.check_update_conditions

    def unchanged(*args):
        return False, check(*args)[1]

    run_pipeline(deps._replace(check_update_conditions=unchanged), force_update=False, last_updated_file="x.json")

    nfl.assert_called_once()
    assert "write_etr" not in f.rec.names()


def test_offseason_logs_one_skip_line_and_never_opens_a_browser(caplog, monkeypatch):
    browser = Mock()
    monkeypatch.setattr(etr_nfl.browser_login, "authenticated_browser_page", browser)
    caplog.set_level("INFO", logger=etr_nfl.__name__)

    etr_nfl.publish_nfl_projections(Mock(), datetime(2026, 6, 18, 10, tzinfo=ET))

    assert [r.getMessage() for r in caplog.records] == ["ETR NFL fetch skipped: off-season"]
    browser.assert_not_called()


@pytest.mark.parametrize(
    ("error", "category", "held"),
    [
        (etr_nfl.browser_login.PlaywrightError("download timeout"), "error", False),
        (etr_nfl.browser_login.BrowserLoginError("login rejected"), "sign_in_required", True),
        (etr_nfl.browser_login.EtrAccountBlockedError("blocked"), "account_blocked", True),
    ],
)
def test_only_shared_account_failures_hold_the_nba_cooldown(tmp_path, monkeypatch, caplog, error, category, held):
    from nba_sheet.services.etr_cooldown import EtrCooldown

    def clock():
        return datetime(2026, 12, 17, 19, tzinfo=ET)

    state = tmp_path / "etr.json"

    @contextmanager
    def browser(*_args):
        raise error
        yield

    monkeypatch.setattr(etr_nfl.config, "etr_cooldown_path", lambda: state)
    monkeypatch.setattr(etr_nfl.browser_login, "LOCK_PATH", str(tmp_path / "browser.lock"))
    monkeypatch.setattr(etr_nfl.browser_login, "authenticated_browser_page", browser)
    cooldown = EtrCooldown(state, clock)

    etr_nfl.publish_nfl_projections(Mock(etr_cooldown=cooldown), clock())

    assert cooldown.contact_hold_active() is held
    assert f"ETR NFL browser failure: category={category}" in caplog.text


def test_pipeline_logs_nfl_failure_without_naming_a_step(caplog):
    f = DepsFactory()

    def boom(*_args):
        raise ValueError("Unexpected NFL projections CSV headers")

    run_pipeline(f.deps(write_nfl_projections=boom), force_update=True, last_updated_file="x.json")

    [record] = [r for r in caplog.records if r.name == "nba_sheet.pipeline" and "NFL" in r.getMessage()]
    assert record.getMessage() == "ETR NFL fetch failed"
    assert record.exc_info is not None
