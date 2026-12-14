from __future__ import annotations

import logging
import math
from collections.abc import Callable
from datetime import datetime
from typing import cast

from curl_cffi import requests as curl_requests
from playwright.sync_api import Error as PlaywrightError

from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED
from nba_sheet.services.implementations.etr.browser_login import (
    LOCK_PATH,
    BrowserLoginError,
    BrowserResponse,
    acquire_lock,
    browser_failure_category,
    fetch_projections_html,
)
from nba_sheet.services.implementations.etr.classifier import classify_etr_page
from nba_sheet.services.implementations.etr.parser import EtrParser
from nba_sheet.services.implementations.etr_service import ETR_HTTP_ERRORS, EtrService
from nba_sheet.services.projections.normalize import get_metric_float, get_position, get_salary_int, get_team
from nba_sheet.services.providers.models import ProviderFetchResult, ProviderUpdate
from nba_sheet.services.types import ProjectionRecord, ProjectionTable

ETR_PROJECTIONS_URL = "https://establishtherun.com/draftkings-nba-projections/"
_DETAIL_LIMIT = 200


def usable_projection(record: ProjectionRecord) -> bool:
    points = get_metric_float(record, "DK Points")
    positions = set(get_position(record).split("/"))
    return (
        bool(get_team(record))
        and positions <= {"PG", "SG", "SF", "PF", "C"}
        and get_salary_int(record) > 0
        and math.isfinite(points)
        and points > 0
    )


def _cf_mitigated(response: object) -> str | None:
    headers = getattr(response, "headers", None)
    return headers.get("cf-mitigated") if headers is not None else None


class EtrProvider:
    def __init__(self, etr_service: EtrService, logger: logging.Logger | None = None) -> None:
        self._etr_service = etr_service
        self._logger = logger or logging.getLogger(__name__)
        self._parser = EtrParser()
        self._failures: dict[str, tuple[str, str]] = {}
        self._not_published: set[str] = set()  # paths that got ETR's "projections not yet available" page
        self._lock_held = False  # the browser fallback was skipped because another run holds the lock

    def _fetch_html_with_browser(self) -> str | None:
        try:
            lock = acquire_lock(LOCK_PATH)
            if lock is None:
                self._logger.info("Another ETR browser login is running; skipping browser fallback.")
                self._lock_held = True
                return None
            with lock:
                return fetch_projections_html(
                    self._etr_service.username,
                    self._etr_service.password,
                    ETR_PROJECTIONS_URL,
                )
        except (
            PlaywrightError,
            BrowserLoginError,
            OSError,
        ) as exc:  # browser, login and lock-file errors are non-fatal
            category = browser_failure_category(exc)
            detail = f"exception={type(exc).__name__}"
            if category != "error":
                detail = f"{detail} detail={str(exc)[:_DETAIL_LIMIT]!r}"
            self._failures["browser"] = (category, detail)
            return None

    def _fetch_requests_response(self) -> curl_requests.Response | None:
        if not getattr(self._etr_service, "is_logged_in", True):
            return None
        try:
            response = self._etr_service.get(ETR_PROJECTIONS_URL)
            if getattr(response, "status_code", 200) == 200:
                return response
            self._logger.warning("ETR projection request returned HTTP %s.", response.status_code)
        except ETR_HTTP_ERRORS as exc:
            self._logger.warning("ETR projection request failed: %s", exc)
        return None

    def _usable_result(
        self, html: str | None, cf_mitigated: str | None = None, *, source: str = "browser"
    ) -> ProviderFetchResult | None:
        fetched = self.fetch(html) if html else None
        if fetched is not None and any(usable_projection(record) for record in fetched.records.values()):
            return fetched
        self._note_unusable(html, cf_mitigated, source)
        return None

    def _note_unusable(self, html: str | None, cf_mitigated: str | None, source: str) -> None:
        if html is None:
            return
        if self._parser.is_not_published(html):
            self._not_published.add(source)  # no failure: it must not hide the real one that led here
            return
        self._failures[source] = (classify_etr_page(html, cf_mitigated).value, f"source={source}")

    def _fetch_usable_via_requests(self) -> tuple[curl_requests.Response, ProviderFetchResult] | None:
        response = self._fetch_requests_response()
        if response is None:
            return None
        fetched = self._usable_result(response.text, _cf_mitigated(response), source="requests")
        return (response, fetched) if fetched is not None else None

    def _fetch_usable_via_browser(self) -> tuple[BrowserResponse, ProviderFetchResult] | None:
        self._logger.info("ETR requests path supplied no usable projections; trying Chromium.")
        html = self._fetch_html_with_browser()
        fetched = self._usable_result(html)
        return (BrowserResponse(text=html), fetched) if html is not None and fetched is not None else None

    def _fetch_usable_projections(self) -> tuple[curl_requests.Response | BrowserResponse, ProviderFetchResult] | None:
        via_requests = self._fetch_usable_via_requests()
        if via_requests is not None:
            return via_requests
        if self._pick_failure_category() == ACCOUNT_BLOCKED:
            return None  # a block page ends the fetch; do not make more calls on a blocked account
        if self.not_published:
            self._logger.info("ETR projections not published yet; keeping cached projections.")
            return None  # ETR answered over requests; the browser would see the same page
        return self._fetch_usable_via_browser()

    def _pick_failure(self) -> tuple[str, str] | None:
        """An account block from either path wins; otherwise the browser's failure, then the requests one."""
        for failure in self._failures.values():
            if failure[0] == ACCOUNT_BLOCKED:
                return failure
        return self._failures.get("browser") or self._failures.get("requests")

    def _pick_failure_category(self) -> str | None:
        failure = self._pick_failure()
        return failure[0] if failure is not None else None

    @property
    def not_published(self) -> bool:
        """The requests path got ETR's "projections not yet available" page: a contact with no data yet."""
        return "requests" in self._not_published

    @property
    def failure_category(self) -> str | None:
        """The last fetch's failure category; None after a success or a lock-held skip."""
        category = self._pick_failure_category()
        return None if self._lock_held and category != ACCOUNT_BLOCKED else category

    def _log_failure(self) -> None:
        failure = self._pick_failure()
        if failure is not None:
            self._logger.warning("ETR fetch failed: category=%s %s", *failure)

    def check_update(self, previous_updated_at: datetime | None, now: Callable[[], datetime]) -> ProviderUpdate:
        self._failures.clear()
        self._not_published.clear()
        self._lock_held = False
        projections = self._fetch_usable_projections()
        if projections is None:
            self._log_failure()
            return ProviderUpdate(
                changed=False,
                updated_at=previous_updated_at,
                metadata={"response": None, "not_published": self.not_published},
            )

        response, fetched = projections
        last_updated_on_etr = self._parser.parse_projections_last_updated(response.text)
        updated_at_is_fallback = False
        if last_updated_on_etr is None:
            self._logger.warning("Could not determine ETR update time. Proceeding with update.")
            last_updated_on_etr = now()
            updated_at_is_fallback = True
        changed = previous_updated_at is None or last_updated_on_etr > previous_updated_at
        return ProviderUpdate(
            changed=changed,
            updated_at=last_updated_on_etr,
            metadata={
                "response": response,
                "projections": fetched,
                "via_browser": isinstance(response, BrowserResponse),
            },
            updated_at_is_fallback=updated_at_is_fallback,
        )

    def fetch(self, html_content: str, include_all: bool = True) -> ProviderFetchResult:
        if include_all:
            main_rows, all_rows = self._parser.parse_etr_tables(html_content)
        else:
            main_rows, all_rows = self._parser.parse_etr_data(html_content), []
        data_dict = cast(ProjectionTable, EtrParser.list_to_dict(main_rows))
        data_dict_all = cast(ProjectionTable, EtrParser.list_to_dict(all_rows))

        return ProviderFetchResult(
            records=data_dict,
            records_all=data_dict_all,
            available=bool(data_dict),
        )
