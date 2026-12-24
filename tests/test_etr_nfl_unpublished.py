import json
import logging
from unittest.mock import Mock

import pytest

from nba_sheet.services import etr_nfl
from nba_sheet.services.etr_cooldown import EtrCooldown
from tests.etr_nfl_helpers import HTML, NOW, SHOWDOWN_HTML, SHOWDOWN_NOW

_PAYLOAD = json.dumps({"rows": [{"message": "Projections not yet available"}]})
_QUOTED = f"const PROJECTION_DATASET_9 = JSON.parse({json.dumps(_PAYLOAD)});"
_TEMPLATE = f"const PROJECTION_DATASET_9 = JSON.parse(`{_PAYLOAD}`);"
_SECTION = '<div class="dk-weekly-projections" data-id="9" data-updated-at="2026-12-18T00:36:57+00:00"></div>'
_LOGOUT = '<a href="/wp-login.php?action=logout">Log out</a>'
_URL = "https://establishtherun.com/page/?token=QUERYSECRET#frag"


def _run(nfl_state, text, source="Main", url=_URL):
    now = NOW if source == "Main" else SHOWDOWN_NOW
    etr = Mock(is_logged_in=True, terminal_failure=None)
    etr.get.return_value = Mock(status_code=200, headers={}, text=text, url=url)
    cooldown = EtrCooldown(nfl_state.cooldown_path, lambda: now)
    services = Mock(etr_service=etr, etr_cooldown=cooldown)
    services.sheet.get_values_from_range.return_value = []
    etr_nfl.publish_nfl_projections(services, now, state=nfl_state)
    assert etr.get.call_count == 1
    return services, cooldown


def _assert_nothing_stored(services, cooldown):
    services.sheet.write_values_to_sheet_range.assert_not_called()
    services.sheet.clear_sheet_range.assert_not_called()
    assert not cooldown.contact_hold_active()


@pytest.mark.parametrize("payload", [_QUOTED, _TEMPLATE])
@pytest.mark.parametrize("section", ["", _SECTION])
def test_main_message_only_payload_is_not_published_yet(nfl_state, caplog, payload, section):
    caplog.set_level(logging.INFO)
    _assert_nothing_stored(*_run(nfl_state, f"{section}<script>{payload}</script>"))
    assert [r.levelname for r in caplog.records if "not published yet" in r.message] == ["INFO"]


@pytest.mark.parametrize("payload", [_QUOTED, _TEMPLATE])
def test_showdown_message_only_payload_is_not_published_yet(nfl_state, caplog, payload):
    caplog.set_level(logging.INFO)
    _assert_nothing_stored(*_run(nfl_state, f"<script>{payload}</script>", "Showdown"))
    assert [r.levelname for r in caplog.records if "not published yet" in r.message] == ["INFO"]


def test_valid_projections_publish_beside_a_message_only_dataset(nfl_state):
    services, _ = _run(nfl_state, HTML + f"<script>{_QUOTED}</script>")
    assert services.sheet.write_values_to_sheet_range.call_count == 2


def test_showdown_valid_projections_publish_beside_a_message_only_dataset(nfl_state):
    services, _ = _run(nfl_state, SHOWDOWN_HTML + f"<script>{_QUOTED}</script>", "Showdown")
    assert services.sheet.write_values_to_sheet_range.call_count == 2


@pytest.mark.parametrize(
    ("body", "login", "logout"),
    [(f"<title>Home</title>{_LOGOUT}", False, True), ('<form action="/wp-login.php"></form>', True, False)],
)
@pytest.mark.parametrize("source", ["Main", "Showdown"])
def test_no_dataset_with_login_markers_warns_cause_unknown(nfl_state, caplog, body, login, logout, source):
    caplog.set_level(logging.INFO)
    _assert_nothing_stored(*_run(nfl_state, body, source))
    warnings = [r for r in caplog.records if r.levelname == "WARNING"]
    assert [w.getMessage() for w in warnings] == [
        f"ETR NFL {source} fetch skipped: no DraftKings projections found, cause unknown"
    ]
    assert f"login_form={login} logout_link={logout}" in caplog.text
    assert "authentication failed" not in caplog.text
    assert "sign_in_required" not in caplog.text


def test_no_dataset_without_markers_raises_after_logging_page_facts(nfl_state, caplog):
    caplog.set_level(logging.INFO)
    with pytest.raises(ValueError, match="Missing DraftKings NFL Main dataset"):
        _run(nfl_state, "<title>Maintenance</title><p>soon</p>")
    assert "source=Main status=200 url=https://establishtherun.com/page/ title='Maintenance'" in caplog.text
    assert "login_form=False logout_link=False" in caplog.text


def test_page_facts_never_log_body_or_query_strings(nfl_state, caplog):
    caplog.set_level(logging.DEBUG)
    _run(nfl_state, f"<title>Hi</title><p>BODYSECRET</p>{_LOGOUT}")
    assert "BODYSECRET" not in caplog.text
    assert "QUERYSECRET" not in caplog.text
    assert "frag" not in caplog.text


def test_other_parse_errors_still_raise_without_page_facts(nfl_state, caplog):
    caplog.set_level(logging.INFO)
    empty = json.dumps(json.dumps({"rows": []}))
    with pytest.raises(ValueError, match="no DraftKings players"):
        _run(nfl_state, f"{_SECTION}<script>const PROJECTION_DATASET_9 = JSON.parse({empty});</script>")
    assert "page facts" not in caplog.text


@pytest.mark.parametrize("source", ["Main", "Showdown"])
def test_malformed_rows_beside_a_message_only_dataset_still_raise(nfl_state, caplog, source):
    caplog.set_level(logging.INFO)
    rows = [{"player": "x", "site": "DraftKings", "salary": "n/a", "projection": 1}]
    bad = json.dumps(json.dumps({"rows": rows}))
    other = _QUOTED.replace("_9", "_8")
    page = f"{_SECTION}<script>{other}</script><script>const PROJECTION_DATASET_9 = JSON.parse({bad});</script>"
    with pytest.raises((KeyError, TypeError)):
        _run(nfl_state, page, source)
    assert "not published yet" not in caplog.text


def test_unparseable_final_url_does_not_hide_the_outcome(nfl_state, caplog):
    caplog.set_level(logging.INFO)
    _assert_nothing_stored(*_run(nfl_state, f"<script>{_QUOTED}</script>", url="http://[::1/x?QUERYSECRET"))
    assert "url=<unparseable>" in caplog.text
    assert "QUERYSECRET" not in caplog.text
