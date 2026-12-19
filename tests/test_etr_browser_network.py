"""Exercise Chromium against loopback only, including automatic redirects and subrequests."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from time import sleep

import pytest
from playwright.sync_api import sync_playwright

from nba_sheet.services.implementations.etr import browser_login

BLOCK_BODY = b"Unusually high activity on this account"


@pytest.fixture
def local_browser(monkeypatch, tmp_path):
    with sync_playwright() as playwright:
        if not Path(playwright.chromium.executable_path).exists():
            pytest.skip("Chromium is not installed")
    responses = {
        "/account": (302, b""),
        "/signed-in": (200, b"You are logged in to the account."),
        "/wp-login.php": (
            200,
            (
                b'<form method="post"><input id="user_login" name="user">'
                b'<input id="user_pass" name="password"><button id="wp-submit">Submit</button></form>'
            ),
        ),
        "/projections": (
            200,
            b"<script>fetch('/first').then(() => fetch('/second'))</script><iframe src='/hold'></iframe>",
        ),
    }
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.path)
            if self.path == "/hold":
                sleep(0.2)  # Hold the load event while the fetch chain runs.
            self._respond(*responses.get(self.path, (200, b"")), length_known=self.path != "/lengthless")

        def do_POST(self):
            seen.append(f"POST {self.path}")
            self.rfile.read(int(self.headers["Content-Length"]))
            self._respond(302, b"")

        def _respond(self, status, body, *, length_known=True):
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            if length_known:
                self.send_header("Content-Length", str(len(body)))
            if status == 302:
                self.send_header("Location", "/signed-in")
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = Thread(target=server.serve_forever)
        worker.start()
        try:
            origin = f"http://127.0.0.1:{server.server_port}"
            monkeypatch.setattr(browser_login, "TIMEOUT_MS", 3000)
            monkeypatch.setattr(browser_login, "ACCOUNT_URL", origin + "/account")
            monkeypatch.setattr(browser_login, "LOGIN_URL", origin + "/wp-login.php")
            monkeypatch.setattr(browser_login, "PROFILE_DIR", str(tmp_path / "profile"))
            monkeypatch.setattr(browser_login, "is_etr_url", lambda url: url.startswith(origin + "/"))
            yield origin + "/projections", responses, seen
        finally:
            server.shutdown()
            worker.join()


@pytest.mark.parametrize(
    ("status", "body", "category"), [(429, b"", "rate_limited"), (403, BLOCK_BODY, "account_blocked")]
)
def test_browser_blocks_requests_after_terminal_subresource(local_browser, status, body, category):
    projections, responses, seen = local_browser
    responses["/first"] = (status, body)

    with pytest.raises(browser_login.BrowserLoginError) as error:
        browser_login.fetch_projections_html("u", "p", projections, headless=True)

    assert browser_login.browser_failure_category(error.value) == category
    assert seen[:3] == ["/account", "/signed-in", "/projections"]
    assert "/first" in seen
    assert "/second" not in seen


def test_browser_preserves_empty_redirects_and_usable_responses(local_browser):
    projections, _, seen = local_browser

    html = browser_login.fetch_projections_html("u", "p", projections, headless=True)

    assert "<iframe" in html
    assert seen[:3] == ["/account", "/signed-in", "/projections"]
    assert "/second" in seen


@pytest.mark.parametrize(
    ("path", "response", "error", "expected_requests"),
    [
        ("/account", (302, BLOCK_BODY), browser_login.EtrResponseUnreadableError, ["/account"]),
        ("/signed-in", (429, b""), browser_login.EtrRateLimitedError, ["/account", "/signed-in"]),
    ],
)
def test_browser_blocks_uninspectable_redirect_and_terminal_redirect_target(
    local_browser, path, response, error, expected_requests
):
    projections, responses, seen = local_browser
    responses[path] = response

    with pytest.raises(error) as failure:
        browser_login.fetch_projections_html("u", "p", projections, headless=True)

    category = "response_uninspectable" if path == "/account" else "rate_limited"
    assert browser_login.browser_failure_category(failure.value) == category
    assert seen == expected_requests


def test_browser_submits_form_and_follows_empty_login_redirect(local_browser):
    projections, responses, seen = local_browser
    responses["/account"] = (200, b"Sign in required")

    html = browser_login.fetch_projections_html("u", "p", projections, headless=True)

    assert "<iframe" in html
    assert seen[:5] == ["/account", "/wp-login.php", "POST /wp-login.php", "/signed-in", "/projections"]


@pytest.mark.parametrize("body", [b"", BLOCK_BODY])
def test_lengthless_redirect_stops_before_location(local_browser, monkeypatch, body):
    projections, responses, seen = local_browser
    responses["/lengthless"] = (302, body)
    monkeypatch.setattr(browser_login, "ACCOUNT_URL", projections.rsplit("/", 1)[0] + "/lengthless")

    with pytest.raises(browser_login.EtrResponseUnreadableError, match="redirect body"):
        browser_login.fetch_projections_html("u", "p", projections, headless=True)

    assert seen == ["/lengthless"]
