import json
import logging
import os
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
import requests
from requests.cookies import RequestsCookieJar

from nba_sheet.cli import check_etr
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.slate_window import SlateWindow
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import PROJECTION_HTML

pytestmark = pytest.mark.usefixtures("frozen_now")


@pytest.fixture(autouse=True)
def _isolate_cookie_file(monkeypatch, tmp_path):
    monkeypatch.setattr(EtrService, "COOKIE_FILE", str(tmp_path / "cookies_etr.pkl"))


BLOCK_PAGE = "<html>We've noticed unusually high activity on this account. Please try again later.</html>"


def _write_state(path, *, until, category="account_blocked", count=5) -> None:
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "failure_count": count,
                "last_category": category,
                "last_attempt_at": None,
                "do_not_contact_before": until.isoformat(),
            }
        )
    )


@pytest.fixture
def state_path(monkeypatch, tmp_path):
    path = tmp_path / "etr_cooldown.json"
    monkeypatch.setenv("NBA_SHEET_ETR_COOLDOWN_FILE", str(path))
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})
    monkeypatch.setattr(check_etr, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(
        check_etr,
        "production_slate_window",
        lambda now: SlateWindow(now + timedelta(hours=5), now + timedelta(hours=7)),
    )
    return path


def _future() -> datetime:
    return FIXED_NOW + timedelta(hours=3)


def _run_rendered(monkeypatch, tmp_path, fetch) -> int:
    monkeypatch.setattr(check_etr, "fetch_projections_html", fetch)
    return check_etr._check_rendered_html(tmp_path / "debug.html")


def _run_chromium(monkeypatch, tmp_path, fetch) -> int:
    jar = RequestsCookieJar()
    jar.set("wordpress_logged_in_test", "synthetic", domain=".establishtherun.com")
    monkeypatch.setattr(
        check_etr,
        "import_module",
        lambda name: SimpleNamespace(YoutubeDL=lambda o: nullcontext(SimpleNamespace(cookiejar=jar))),
    )

    def get(session, url, **kwargs):
        response = requests.Response()
        response.status_code = 200
        response._content = fetch().encode()
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    return check_etr._check_chromium(None)


def _run_default(monkeypatch, tmp_path, fetch) -> int:
    monkeypatch.setattr(EtrService, "load_cookies", lambda self: setattr(self, "is_logged_in", True) or True)

    def get(self, url):
        response = requests.Response()
        response.status_code = 200
        response._content = fetch().encode()
        return response

    monkeypatch.setattr(EtrService, "get", get)
    return check_etr.main()


def _page(*args, **kwargs):
    return BLOCK_PAGE


def _boom(*args, **kwargs):
    raise TimeoutError("boom")


RUNNERS = {"rendered": _run_rendered, "chromium": _run_chromium, "default": _run_default}


def _adapt(mode, fetch):
    """Rendered mode's fetch takes the browser signature; the others take no arguments."""
    return fetch if mode == "rendered" else (lambda: fetch())


@pytest.mark.parametrize("mode", RUNNERS)
def test_active_cooldown_is_reported_and_warned(mode, state_path, monkeypatch, tmp_path, capsys, caplog) -> None:
    until = _future()
    _write_state(state_path, until=until)
    caplog.set_level(logging.WARNING)
    RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    result = json.loads(capsys.readouterr().out)
    assert result["cooldown"] == {"active": True, "category": "account_blocked", "until": until.isoformat()}
    warning = " ".join(r.getMessage() for r in caplog.records if r.levelno == logging.WARNING)
    assert "account_blocked" in warning and until.isoformat() in warning


@pytest.mark.parametrize("mode", RUNNERS)
def test_check_is_not_blocked_by_an_ordinary_cooldown(mode, state_path, monkeypatch, tmp_path, capsys) -> None:
    _write_state(state_path, until=_future(), category="unusable_projections")
    code = RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    assert code == 0
    assert json.loads(capsys.readouterr().out)["usable_rows"] == 1


@pytest.mark.parametrize("mode", RUNNERS)
@pytest.mark.parametrize("fetch", [_page, _boom], ids=["block_page", "failing_fetch"])
def test_state_file_is_never_written(mode, fetch, state_path, monkeypatch, tmp_path, capsys) -> None:
    if mode != "rendered" and fetch is _boom:
        pytest.skip("only the browser mode raises from its fetch")
    _write_state(state_path, until=_future())
    os.utime(state_path, (1, 1))
    before = state_path.read_bytes()
    RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, fetch))
    capsys.readouterr()
    assert state_path.read_bytes() == before
    assert state_path.stat().st_mtime == 1


@pytest.mark.parametrize("mode", RUNNERS)
def test_missing_state_is_not_created_and_not_reported(mode, state_path, monkeypatch, tmp_path, capsys) -> None:
    code = RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    assert code == 0
    assert "cooldown" not in json.loads(capsys.readouterr().out)
    assert not state_path.exists()


@pytest.mark.parametrize("contents", ["", "{not json", "[]", '{"version": 99}'])
@pytest.mark.parametrize("mode", RUNNERS)
def test_corrupt_state_does_not_break_check(mode, contents, state_path, monkeypatch, tmp_path, capsys) -> None:
    state_path.write_text(contents)
    code = RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    assert code == 0
    assert "cooldown" not in json.loads(capsys.readouterr().out)
    assert state_path.read_text() == contents


@pytest.mark.parametrize("mode", RUNNERS)
def test_expired_cooldown_is_not_reported(mode, state_path, monkeypatch, tmp_path, capsys) -> None:
    _write_state(state_path, until=FIXED_NOW - timedelta(minutes=1))
    RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    assert "cooldown" not in json.loads(capsys.readouterr().out)


def _write_raw(path, **fields) -> None:
    base = {"version": 1, "failure_count": 0, "last_category": None, "last_attempt_at": None}
    path.write_text(json.dumps({**base, **fields}))


@pytest.mark.parametrize("mode", RUNNERS)
def test_interval_not_elapsed_is_a_fetch_interval_not_a_cooldown(
    mode, state_path, monkeypatch, tmp_path, capsys, caplog
) -> None:
    last = FIXED_NOW
    _write_raw(state_path, last_attempt_at=last.isoformat())
    caplog.set_level(logging.INFO)
    RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    result = json.loads(capsys.readouterr().out)
    assert "cooldown" not in result
    assert result["fetch_interval"]["elapsed"] is False
    assert datetime.fromisoformat(result["fetch_interval"]["until"]).astimezone(UTC) > last
    assert not [r for r in caplog.records if r.name == check_etr.logger.name and r.levelno >= logging.WARNING]
    assert "cooldown" not in caplog.text


@pytest.mark.parametrize("mode", RUNNERS)
def test_after_last_tip_is_reported_as_such_without_a_warning(
    mode, state_path, monkeypatch, tmp_path, capsys, caplog
) -> None:
    from nba_sheet.services.etr_cooldown import CooldownDecision

    monkeypatch.setattr(check_etr.EtrCooldown, "peek", lambda _self: CooldownDecision(False, "after_last_tip", None))
    caplog.set_level(logging.INFO)
    RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    result = json.loads(capsys.readouterr().out)
    assert "cooldown" not in result
    assert result["after_last_tip"] is True
    assert not [r for r in caplog.records if r.name == check_etr.logger.name and r.levelno >= logging.WARNING]


@pytest.mark.parametrize("mode", RUNNERS)
def test_nba_schedule_skip_is_reported_without_a_warning(
    mode, state_path, monkeypatch, tmp_path, capsys, caplog
) -> None:
    monkeypatch.setattr(check_etr, "production_slate_window", lambda _now: None)
    caplog.set_level(logging.INFO)
    code = RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))

    assert code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["nba_schedule"] == {"skipped": True, "until": None}
    assert "cooldown" not in result
    assert not [r for r in caplog.records if r.name == check_etr.logger.name and r.levelno >= logging.WARNING]
    assert not state_path.exists()


@pytest.mark.parametrize("mode", RUNNERS)
def test_login_failure_cooldown_is_reported_as_the_shared_cooldown(
    mode, state_path, monkeypatch, tmp_path, capsys, caplog
) -> None:
    until = _future()
    _write_raw(
        state_path, failure_count=1, last_category="requests_login_failed", do_not_contact_before=until.isoformat()
    )
    caplog.set_level(logging.WARNING)
    RUNNERS[mode](monkeypatch, tmp_path, _adapt(mode, lambda *a, **k: PROJECTION_HTML))
    result = json.loads(capsys.readouterr().out)
    assert result["cooldown"] == {"active": True, "category": "requests_login_failed", "until": until.isoformat()}
    assert "login_cooldown" not in result
    assert "browser fallback" not in caplog.text
    assert "requests_login_failed" in caplog.text and until.isoformat() in caplog.text
