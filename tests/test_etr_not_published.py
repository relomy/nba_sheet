"""#229: ETR's message-only "projections not yet available" page is a contact with no data yet, not a failure."""

from datetime import timedelta

import pytest

from nba_sheet.services.etr_cooldown import LOGIN_FAILED
from tests.etr_helpers import PREVIOUS, SIGN_IN, T0, EtrRun
from tests.test_etr_shared_cooldown import slate_run  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("frozen_now")

NOT_PUBLISHED = """
<script>window.PROJECTION_DATASET_1 = JSON.parse(`{"rows":[{"message":"NBA DFS Projections will release at 12 PM EST"}]}`)</script>
"""


@pytest.fixture
def run(tmp_path, monkeypatch):
    return EtrRun(tmp_path, monkeypatch)


def test_requests_path_not_published_skips_browser_clears_cooldown_and_keeps_cache(run, caplog) -> None:
    run.invoke()  # a login failure starts the cooldown
    assert run.state()["failure_count"] == 1
    run.clock.now = run.until()
    run.etr.login_ok = True
    run.etr.page = NOT_PUBLISHED
    browsers_before = run.browser_starts
    with caplog.at_level("INFO"):
        check = run.invoke()
    assert run.browser_starts == browsers_before
    assert check.etr_response is None
    assert check.last_updated_on_etr == PREVIOUS
    state = run.state()
    assert (state["failure_count"], state["last_category"], state["do_not_contact_before"]) == (0, None, None)
    assert "ETR projections not published yet; keeping cached projections" in caplog.text
    assert "ETR fetch failed" not in caplog.text


def test_requests_path_not_published_allows_the_next_attempt_after_the_minimum_interval(run) -> None:
    run.etr.login_ok = True
    run.etr.page = NOT_PUBLISHED
    run.invoke()
    run.clock.now = T0 + timedelta(hours=1)
    run.etr.page = run.browser_html
    check = run.invoke()
    assert run.etr.gets == 2
    assert check.etr_projections is not None


def test_requests_path_not_published_sends_no_alert(slate_run) -> None:  # noqa: F811
    slate_run.etr.login_ok = True
    slate_run.etr.page = NOT_PUBLISHED
    slate_run.invoke()
    assert slate_run.sent == []


def test_browser_not_published_after_login_failure_keeps_the_login_failure(run) -> None:
    run.browser_html = NOT_PUBLISHED
    run.invoke()
    state = run.state()
    assert run.browser_starts == 1
    assert (state["failure_count"], state["last_category"]) == (1, LOGIN_FAILED)


def test_browser_not_published_after_unusable_requests_page_keeps_the_requests_failure(run) -> None:
    run.etr.login_ok = True
    run.etr.page = SIGN_IN
    run.browser_html = NOT_PUBLISHED
    run.invoke()
    state = run.state()
    assert run.browser_starts == 1
    assert (state["failure_count"], state["last_category"]) == (1, "sign_in_required")


def test_real_sign_in_page_from_the_browser_is_still_sign_in_required(run) -> None:
    run.etr.login_ok = True
    run.etr.page = SIGN_IN
    run.browser_html = SIGN_IN
    run.invoke()
    assert run.state()["last_category"] == "sign_in_required"
    assert run.browser_starts == 1
