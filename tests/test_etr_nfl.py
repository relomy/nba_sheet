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
CSV = (
    "Player,Pos,Team,Opp,DK Proj,FD Proj,FFPC Proj,Standard Proj,Half PPR Proj,Full PPR Proj,DK Ceiling,FD Ceiling,Slate\n"
    '"One, QB",QB,KC,DEN,22,21,20,20,20,20,30,29,Main\n'
    "Two QB,QB,DEN,KC,20,19,18,18,18,18,28,27,Showdown\n"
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
    assert bool(etr_nfl.nfl_window(datetime(2026, 12, day, hour, minute, tzinfo=ET))) is due


def test_no_offseason_window():
    assert etr_nfl.nfl_window(datetime(2026, 6, 18, 10, tzinfo=ET)) is None


def _page():
    page = Mock()
    page.content.return_value = "NFL Weekly Projections"
    page.locator.return_value.inner_text.return_value = f"NFL Weekly Projections\n{STAMP}"
    return page


@pytest.mark.parametrize("changed", [True, False])
def test_publish_uses_source_stamp_and_keeps_all_slates(changed):
    from unittest.mock import MagicMock

    download = MagicMock()
    download.__enter__.return_value.value.path.return_value.open.return_value = StringIO(CSV)
    page = _page()
    page.expect_download.return_value = download
    sheet = Mock()
    sheet.get_values_from_range.return_value = [] if changed else [["Last Updated", STAMP]]

    etr_nfl._publish_page(page, sheet)

    if changed:
        body, stamp = sheet.write_values_to_sheet_range.call_args_list
        assert body.args[1] == "A3"
        assert body.args[0][1][0] == "One, QB"
        assert body.args[0][2][-1] == "Showdown"
        assert stamp.args == ([["Last Updated", STAMP]], "A1:B1")
        assert stamp.kwargs == {"sheet_name": "ETR NFL Projections"}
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
