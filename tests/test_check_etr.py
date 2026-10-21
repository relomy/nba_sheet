import json

import pytest
import requests

from nba_sheet.cli import check_etr
from nba_sheet.services.implementations.etr_service import EtrService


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
