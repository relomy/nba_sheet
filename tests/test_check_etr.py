import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest
import requests
from requests.cookies import RequestsCookieJar

from nba_sheet.cli import check_etr
from nba_sheet.services.implementations.etr_service import EtrService
from tests.etr_helpers import PROJECTION_HTML


def test_rendered_html_diagnostic_uses_explicit_path(monkeypatch, tmp_path, capsys):
    output = tmp_path / "debug.html"
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})
    monkeypatch.setattr(check_etr, "LOCK_PATH", str(tmp_path / "etr.lock"))

    def fetch(username, password, url, *, debug_html_path):
        assert (username, password, url) == ("u", "p", check_etr.ETR_PROJECTIONS_URL)
        assert debug_html_path == output
        debug_html_path.write_text(PROJECTION_HTML)
        return PROJECTION_HTML

    monkeypatch.setattr(check_etr, "fetch_projections_html", fetch)

    assert check_etr._check_rendered_html(output) == 0
    assert json.loads(capsys.readouterr().out) == {"url": check_etr.ETR_PROJECTIONS_URL, "usable_rows": 1}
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
    monkeypatch.setattr(EtrService, "login", lambda self: None)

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

    def login(self):
        self.is_logged_in = True
        self.save_cookies()

    def get(self, url):
        response = requests.Response()
        response.status_code = 200
        response._content = b"<html>No projections</html>"
        return response

    monkeypatch.setattr(EtrService, "login", login)
    monkeypatch.setattr(EtrService, "get", get)
    assert check_etr.main() == 1
    result = json.loads(capsys.readouterr().out)
    assert result["projection_rows"] == 0
    assert result["status"] == 200
    assert cookie.read_bytes() == b"existing session"


def test_check_etr_success_checks_production_url(monkeypatch, capsys):
    monkeypatch.setattr(check_etr, "load_config", lambda: {"etr_username": "u", "etr_password": "p"})

    def login(self):
        self.is_logged_in = True

    def get(self, url):
        assert url == check_etr.ETR_PROJECTIONS_URL
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        response._content = b"""<div class="nba-dfs-projections" data-updated-at="2026-10-20T18:42:00-0400">
            <table><thead><tr><th>Name</th><th>Team</th><th>DK Position</th><th>DK Salary</th><th>DK Points</th></tr></thead>
            <tbody><tr><td>Player A</td><td>BOS</td><td>PG</td><td>5400</td><td>30.1</td></tr></tbody></table></div>"""
        return response

    monkeypatch.setattr(EtrService, "login", login)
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

    def login(self):
        self.is_logged_in = True

    def get(self, url):
        response = requests.Response()
        response.status_code = 200
        response._content = f"""<table><thead><tr><th>Name</th><th>Team</th><th>DK Position</th><th>DK Salary</th><th>DK Points</th></tr></thead>
        <tbody><tr><td>Player A</td><td>BOS</td><td>{position}</td><td>{salary}</td><td>{points}</td></tr></tbody></table>""".encode()
        return response

    monkeypatch.setattr(EtrService, "login", login)
    monkeypatch.setattr(EtrService, "get", get)
    assert check_etr.main() == 1
