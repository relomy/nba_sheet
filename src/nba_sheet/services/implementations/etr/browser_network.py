"""Pause Chromium traffic before releasing responses or sending follow-up requests."""

from __future__ import annotations

from base64 import b64decode
from collections import deque
from collections.abc import Callable
from typing import Any

from playwright.sync_api import CDPSession
from playwright.sync_api import Error as PlaywrightError

from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, terminal_category


class BrowserNetworkGuard:
    """Inspect ETR responses while Chromium still controls cookies, TLS and redirects."""

    def __init__(self, session: CDPSession, is_provider_url: Callable[[str], bool]) -> None:
        self.category: EtrPageCategory | None = None
        self.error: str | None = None
        self._session = session
        self._is_provider_url = is_provider_url
        self._pending: deque[dict[str, Any]] = deque()
        self._draining = False
        session.on("Fetch.requestPaused", self._paused)
        session.send("Network.setCacheDisabled", {"cacheDisabled": True})
        session.send("Fetch.enable", {"patterns": [{"urlPattern": "http*"}]})

    def _paused(self, event: dict[str, Any]) -> None:
        self._pending.append(event)
        if self._draining:
            return
        # Sync Playwright can dispatch more events while a CDP command is pending.
        self._draining = True
        try:
            while self._pending:
                self._handle(self._pending.popleft())
        finally:
            self._draining = False

    def _handle(self, event: dict[str, Any]) -> None:
        params = {"requestId": event["requestId"]}
        try:
            if "responseStatusCode" in event:
                self._inspect(event)
            if self.category is not None or self.error is not None:
                self._session.send("Fetch.failRequest", {**params, "errorReason": "Aborted"})
            elif "responseStatusCode" in event or "responseErrorReason" in event:
                self._session.send("Fetch.continueResponse", params)
            else:
                intercept = self._is_provider_url(event["request"]["url"])
                self._session.send("Fetch.continueRequest", {**params, "interceptResponse": intercept})
        except PlaywrightError as exc:
            self.error = f"Could not enforce the ETR browser response guard: {exc}"

    def _inspect(self, event: dict[str, Any]) -> None:
        if self.category is not None or self.error is not None:
            return
        status = event["responseStatusCode"]
        self.category = terminal_category(status, "")
        headers = {header["name"].lower(): header["value"] for header in event.get("responseHeaders", [])}
        if self.category or _has_no_body(event["request"]["method"], status, headers):
            return
        if status in (301, 302, 303, 307, 308) and "location" in headers:
            # Chromium exposes neither Fetch.getResponseBody nor a body stream for redirects.
            self.error = f"Could not inspect ETR HTTP {status} redirect body before following it."
            return
        try:
            response = self._session.send("Fetch.getResponseBody", {"requestId": event["requestId"]})
        except PlaywrightError as exc:
            self.error = f"Could not inspect ETR HTTP {status} response body: {exc}"
            return
        self.category = terminal_category(status, _decode_body(response))


def _has_no_body(method: str, status: int, headers: dict[str, str]) -> bool:
    declared_empty = headers.get("content-length") == "0" and "transfer-encoding" not in headers
    return method == "HEAD" or status in (204, 205, 304) or declared_empty


def _decode_body(response: dict[str, Any]) -> str:
    body = response["body"]
    if response["base64Encoded"]:
        return b64decode(body).decode("utf-8", errors="replace")
    return body
