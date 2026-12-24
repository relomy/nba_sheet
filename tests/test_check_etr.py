import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
import requests
from requests.cookies import RequestsCookieJar

from nba_sheet.cli import check_etr
from nba_sheet.services.implementations.etr.browser_login import BrowserLoginError
from nba_sheet.services.implementations.etr_service import EtrService
from tests.etr_helpers import PROJECTION_HTML

pytestmark = pytest.mark.usefixtures("frozen_now")


@pytest.fixture(autouse=True)
def _isolate_cookie_file(monkeypatch, tmp_path):
    monkeypatch.setattr(EtrService, "COOKIE_FILE", str(tmp_path / "cookies_etr.pkl"))


def test_rendered_html_diagnostic_uses_explicit_path(monkeypatch, tmp_path, capsys):
    output = tmp_path / "debug.html"
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})
    monkeypatch.setattr(check_etr, "LOCK_PATH", str(tmp_path / "etr.lock"))

    def fetch(username, password, url, *, debug_html_path, **_shared):
        assert (username, password, url) == ("u", "p", check_etr.ETR_PROJECTIONS_URL)
        assert debug_html_path == output
        debug_html_path.write_text(PROJECTION_HTML)
        return PROJECTION_HTML

    monkeypatch.setattr(check_etr, "fetch_projections_html", fetch)

    assert check_etr._check_rendered_html(output) == 0
    assert json.loads(capsys.readouterr().out) == {
        "url": check_etr.ETR_PROJECTIONS_URL,
        "usable_rows": 1,
        "nba_schedule": {"skipped": True, "until": None},
    }
    assert output.read_text() == PROJECTION_HTML


def test_chromium_check_sends_only_etr_login_and_stops_on_challenge(monkeypatch, capsys):
    jar = RequestsCookieJar()
    jar.set("wordpress_logged_in_test", "synthetic", domain=".establishtherun.com")
    jar.set("cf_clearance", "synthetic", domain=".establishtherun.com")
    jar.set("wordpress_logged_in_other", "synthetic", domain="example.org")
    response = requests.Response()
    response.status_code = 403
    response.headers["cf-mitigated"] = "challenge"

    def browser(options):
        assert options["cookiesfrombrowser"] == ("chromium", "Profile 1")
        return nullcontext(SimpleNamespace(cookiejar=jar))

    def get(session, url, **kwargs):
        assert url == check_etr.ETR_PROJECTIONS_URL
        assert kwargs["allow_redirects"] is False
        assert list(session.cookies.keys()) == ["wordpress_logged_in_test"]
        return response

    monkeypatch.setattr(check_etr, "import_module", lambda name: SimpleNamespace(YoutubeDL=browser))
    monkeypatch.setattr(requests.Session, "get", get)
    assert check_etr._check_chromium("Profile 1") == 1
    output = json.loads(capsys.readouterr().out)
    assert output["cloudflare_challenge"] is True
    assert output["usable_rows"] == 0


def test_check_etr_failed_auth_exits_nonzero_without_fetching(monkeypatch, capsys):
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})
    monkeypatch.setattr(EtrService, "load_cookies", lambda self: False)

    def unexpected_get(self, url):
        raise AssertionError("Diagnostic fetched projections after failed authentication")

    monkeypatch.setattr(EtrService, "get", unexpected_get)
    assert check_etr.main() == 1
    assert json.loads(capsys.readouterr().out)["authenticated"] is False


def test_check_etr_isolates_cookie_state_and_rejects_missing_projections(monkeypatch, tmp_path, capsys):
    cookie = tmp_path / "existing.pkl"
    cookie.write_bytes(b"existing session")
    monkeypatch.setattr(EtrService, "COOKIE_FILE", str(cookie))
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})

    def load_cookies(self):
        self.is_logged_in = True
        self.save_cookies()
        return True

    def get(self, url):
        response = requests.Response()
        response.status_code = 200
        response._content = b"<html>No projections</html>"
        return response

    monkeypatch.setattr(EtrService, "load_cookies", load_cookies)
    monkeypatch.setattr(EtrService, "get", get)
    assert check_etr.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["projection_rows"] == 0
    assert result["status"] == 200
    assert cookie.read_bytes() == b"existing session"


def test_check_etr_success_checks_production_url(monkeypatch, capsys):
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})

    def load_cookies(self):
        self.is_logged_in = True
        return True

    def get(self, url):
        assert url == check_etr.ETR_PROJECTIONS_URL
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response._content = b"""<div class="nba-dfs-projections" data-updated-at="2026-10-20T18:42:00-0400">
            <table><thead><tr><th>Name</th><th>Team</th><th>DK Position</th><th>DK Salary</th><th>DK Points</th></tr></thead>
            <tbody><tr><td>Player A</td><td>BOS</td><td>PG</td><td>5400</td><td>30.1</td></tr></tbody></table></div>"""
        return response

    monkeypatch.setattr(EtrService, "load_cookies", load_cookies)
    monkeypatch.setattr(EtrService, "get", get)
    assert check_etr.main() == 0
    result = json.loads(capsys.readouterr().out)
    assert result["projection_rows"] == 1
    assert result["updated_at"] == "2026-10-20T22:42:00+00:00"
    assert result["content_type"] == "text/html"


@pytest.mark.parametrize(
    "points,position,salary", [("", "PG", "5400"), ("nan", "PG", "5400"), ("30", "", "5400"), ("30", "PG", "")]
)
def test_check_etr_rejects_unusable_projection_schema(monkeypatch, capsys, points, position, salary):
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})

    def load_cookies(self):
        self.is_logged_in = True
        return True

    def get(self, url):
        response = requests.Response()
        response.status_code = 200
        response._content = f"""<table><thead><tr><th>Name</th><th>Team</th><th>DK Position</th><th>DK Salary</th><th>DK Points</th></tr></thead>
        <tbody><tr><td>Player A</td><td>BOS</td><td>{position}</td><td>{salary}</td><td>{points}</td></tr></tbody></table>""".encode()
        return response

    monkeypatch.setattr(EtrService, "load_cookies", load_cookies)
    monkeypatch.setattr(EtrService, "get", get)
    assert check_etr.main() == 1


BLOCK_PAGE = (
    "<html><body><p>We’ve noticed unusually high activity on this account. Please try again later.</p></body></html>"
)


def _stub_rendered(monkeypatch, tmp_path, fetch):
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "user1", "etr_password": "s3cret-pw"})
    monkeypatch.setattr(check_etr, "LOCK_PATH", str(tmp_path / "etr.lock"))
    monkeypatch.setattr(check_etr, "fetch_projections_html", fetch)


def test_rendered_html_reports_exception_class_and_redacted_message(monkeypatch, tmp_path, capsys):
    def fetch(username, password, url, *, debug_html_path, **_shared):
        raise TimeoutError(f"timed out for {username} with {password} " + "x" * 1000)

    _stub_rendered(monkeypatch, tmp_path, fetch)
    assert check_etr._check_rendered_html(tmp_path / "debug.html") == 1
    out = capsys.readouterr().out
    result = json.loads(out)
    assert result["category"] == "error"
    assert result["exception_class"] == "TimeoutError"
    assert result["usable_rows"] == 0
    assert "s3cret-pw" not in out and "user1" not in out
    assert 0 < len(result["exception_message"]) <= 200


def test_rendered_html_reports_login_failure_as_sign_in_required(monkeypatch, tmp_path, capsys):
    def fetch(username, password, url, *, debug_html_path, **_shared):
        raise BrowserLoginError("ETR login form not found.")

    _stub_rendered(monkeypatch, tmp_path, fetch)
    assert check_etr._check_rendered_html(tmp_path / "debug.html") == 1
    result = json.loads(capsys.readouterr().out)
    assert result["category"] == "sign_in_required"
    assert result["exception_class"] == "BrowserLoginError"


def test_rendered_html_reports_block_page_as_account_blocked(monkeypatch, tmp_path, capsys):
    _stub_rendered(monkeypatch, tmp_path, lambda *a, **k: BLOCK_PAGE)
    assert check_etr._check_rendered_html(tmp_path / "debug.html") == 1
    result = json.loads(capsys.readouterr().out)
    assert result["category"] == "account_blocked"
    assert result["usable_rows"] == 0
    assert "exception_class" not in result


def test_rendered_html_reports_empty_page_as_unusable_projections(monkeypatch, tmp_path, capsys):
    _stub_rendered(monkeypatch, tmp_path, lambda *a, **k: "<html>nothing</html>")
    assert check_etr._check_rendered_html(tmp_path / "debug.html") == 1
    assert json.loads(capsys.readouterr().out)["category"] == "unusable_projections"


def test_rendered_html_lock_held_keeps_browser_profile_locked(monkeypatch, tmp_path, capsys):
    _stub_rendered(monkeypatch, tmp_path, lambda *a, **k: "")
    monkeypatch.setattr(check_etr, "acquire_lock", lambda path: None)
    assert check_etr._check_rendered_html(tmp_path / "debug.html") == 1
    assert json.loads(capsys.readouterr().out)["error"] == "browser_profile_locked"


def test_chromium_check_reports_block_page_category(monkeypatch, capsys):
    jar = RequestsCookieJar()
    jar.set("wordpress_logged_in_test", "synthetic", domain=".establishtherun.com")
    response = requests.Response()
    response.status_code = 200
    response._content = BLOCK_PAGE.encode()
    monkeypatch.setattr(
        check_etr,
        "import_module",
        lambda name: SimpleNamespace(YoutubeDL=lambda o: nullcontext(SimpleNamespace(cookiejar=jar))),
    )
    monkeypatch.setattr(requests.Session, "get", lambda session, url, **kw: response)
    assert check_etr._check_chromium(None) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["category"] == "account_blocked"
    assert result["cloudflare_challenge"] is False


def test_chromium_check_does_not_call_a_usable_page_a_challenge(monkeypatch, capsys):
    jar = RequestsCookieJar()
    jar.set("wordpress_logged_in_test", "synthetic", domain=".establishtherun.com")
    response = requests.Response()
    response.status_code = 200
    response._content = (PROJECTION_HTML + "<div class='cf-turnstile'></div>").encode()
    monkeypatch.setattr(
        check_etr,
        "import_module",
        lambda name: SimpleNamespace(YoutubeDL=lambda o: nullcontext(SimpleNamespace(cookiejar=jar))),
    )
    monkeypatch.setattr(requests.Session, "get", lambda session, url, **kw: response)
    assert check_etr._check_chromium(None) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["cloudflare_challenge"] is False
    assert result["usable_rows"] == 1
    assert "category" not in result


def test_default_mode_reports_block_page_category(monkeypatch, capsys):
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})
    monkeypatch.setattr(EtrService, "load_cookies", lambda self: setattr(self, "is_logged_in", True) or True)

    def get(self, url):
        response = requests.Response()
        response.status_code = 200
        response._content = BLOCK_PAGE.encode()
        return response

    monkeypatch.setattr(EtrService, "get", get)
    assert check_etr.main() == 1
    assert json.loads(capsys.readouterr().out)["category"] == "account_blocked"
