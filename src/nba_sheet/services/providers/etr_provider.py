from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import partial
from typing import TYPE_CHECKING, cast

from curl_cffi import requests as curl_requests
from playwright.sync_api import Error as PlaywrightError

from nba_sheet.services.etr_outcome import (
    Delivered,
    EtrOutcome,
    EtrUpdate,
    Failed,
    LockHeld,
    NotAttempted,
    NotPublished,
)
from nba_sheet.services.implementations.etr.browser_login import (
    LOCK_PATH,
    BrowserLoginError,
    BrowserResponse,
    acquire_lock,
    browser_failure_category,
    fetch_projections_html,
)
from nba_sheet.services.implementations.etr.classifier import TERMINAL_CATEGORIES, classify_etr_page, terminal_category
from nba_sheet.services.implementations.etr.parser import EtrParser
from nba_sheet.services.implementations.etr_service import ETR_HTTP_ERRORS, EtrService
from nba_sheet.services.projections.normalize import get_metric_float, get_position, get_salary_int, get_team
from nba_sheet.services.providers.models import ProviderFetchResult
from nba_sheet.services.types import ProjectionRecord, ProjectionTable

if TYPE_CHECKING:
    from nba_sheet.services.etr_cooldown import CooldownDecision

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


@dataclass
class _Attempt:
    """What one ``check_update`` saw: failures by path, paths that got ETR's not-published page, a lock skip."""

    failures: dict[str, tuple[str, str]] = field(default_factory=dict)
    not_published: set[str] = field(default_factory=set)
    lock_held: bool = False  # the browser fallback was skipped because another run holds the lock
    contact_hold: CooldownDecision | None = None

    def failure(self) -> tuple[str, str] | None:
        """An account block from either path wins; otherwise the browser's failure, then the requests one."""
        for failure in self.failures.values():
            if failure[0] in TERMINAL_CATEGORIES:
                return failure
        return self.failures.get("browser") or self.failures.get("requests")

    def failure_category(self) -> str | None:
        failure = self.failure()
        return failure[0] if failure is not None else None

    def requests_not_published(self) -> bool:
        return "requests" in self.not_published

    def incomplete_outcome(self) -> EtrOutcome:
        return NotAttempted(self.contact_hold) if self.contact_hold is not None else self.outcome()

    def outcome(self) -> EtrOutcome:
        """The attempt's outcome when it produced no projections."""
        category = self.failure_category()
        if category in TERMINAL_CATEGORIES:
            return Failed(category)
        if self.requests_not_published():
            return NotPublished()
        if category is not None and not self.lock_held:
            return Failed(category)
        return LockHeld(not_published="browser" in self.not_published)


class EtrProvider:
    def __init__(
        self,
        etr_service: EtrService,
        logger: logging.Logger | None = None,
        *,
        fetch_html: Callable[..., str] | None = None,
        lock_path: str | None = None,
        contact_hold: Callable[[], CooldownDecision | None] | None = None,
    ) -> None:
        self._etr_service = etr_service
        self._logger = logger or logging.getLogger(__name__)
        self._parser = EtrParser()
        self._fetch_html = fetch_html or partial(fetch_projections_html, session=etr_service)
        self._lock_path = lock_path or LOCK_PATH
        self._contact_hold = contact_hold

    def _fetch_html_with_browser(self, attempt: _Attempt) -> str | None:
        try:
            lock = acquire_lock(self._lock_path)
            if lock is None:
                self._logger.info("Another ETR browser login is running; skipping browser fallback.")
                attempt.lock_held = True
                return None
            with lock:
                return self._fetch_html(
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
            attempt.failures["browser"] = (category, detail)
            return None

    def _fetch_requests_response(self, attempt: _Attempt) -> curl_requests.Response | None:
        if not getattr(self._etr_service, "is_logged_in", True):
            return None
        try:
            response = self._etr_service.get(ETR_PROJECTIONS_URL)
            status = getattr(response, "status_code", 200)
            terminal = terminal_category(status, response.text)
            if terminal is not None:
                attempt.failures["requests"] = (terminal.value, f"status={status}")
                return None
            if status == 200:
                return response
            self._logger.warning("ETR projection request returned HTTP %s.", response.status_code)
        except ETR_HTTP_ERRORS as exc:
            self._logger.warning("ETR projection request failed: %s", exc)
        return None

    def _usable_result(
        self, attempt: _Attempt, html: str | None, cf_mitigated: str | None = None, *, source: str = "browser"
    ) -> ProviderFetchResult | None:
        if html:
            terminal = terminal_category(200, html)
            if terminal is not None:
                attempt.failures[source] = (terminal.value, f"source={source}")
                return None
            fetched = self.fetch(html)
            if any(usable_projection(record) for record in fetched.records.values()):
                return fetched
        self._note_unusable(attempt, html, cf_mitigated, source)
        return None

    def _note_unusable(self, attempt: _Attempt, html: str | None, cf_mitigated: str | None, source: str) -> None:
        if html is None:
            return
        if self._parser.is_not_published(html):
            attempt.not_published.add(source)  # no failure: it must not hide the real one that led here
            return
        attempt.failures[source] = (classify_etr_page(html, cf_mitigated).value, f"source={source}")

    def _fetch_usable_via_requests(
        self, attempt: _Attempt
    ) -> tuple[curl_requests.Response, ProviderFetchResult] | None:
        response = self._fetch_requests_response(attempt)
        if response is None:
            return None
        fetched = self._usable_result(attempt, response.text, _cf_mitigated(response), source="requests")
        return (response, fetched) if fetched is not None else None

    def _fetch_usable_via_browser(self, attempt: _Attempt) -> tuple[BrowserResponse, ProviderFetchResult] | None:
        if self._contact_hold is not None and (hold := self._contact_hold()) is not None:
            attempt.contact_hold = hold
            self._logger.info("ETR browser fallback skipped: category=%s", hold.category)
            return None
        self._logger.info("ETR requests path supplied no usable projections; trying Chromium.")
        html = self._fetch_html_with_browser(attempt)
        fetched = self._usable_result(attempt, html)
        return (BrowserResponse(text=html), fetched) if html is not None and fetched is not None else None

    def _fetch_usable_projections(
        self, attempt: _Attempt
    ) -> tuple[curl_requests.Response | BrowserResponse, ProviderFetchResult] | None:
        via_requests = self._fetch_usable_via_requests(attempt)
        if via_requests is not None:
            return via_requests
        if attempt.failure_category() in TERMINAL_CATEGORIES:
            return None  # a block page ends the fetch; do not make more calls on a blocked account
        if attempt.requests_not_published():
            self._logger.info("ETR projections not published yet; keeping cached projections.")
            return None  # ETR answered over requests; the browser would see the same page
        return self._fetch_usable_via_browser(attempt)

    def _log_failure(self, attempt: _Attempt) -> None:
        failure = attempt.failure()
        if failure is not None:
            self._logger.warning("ETR fetch failed: category=%s %s", *failure)

    def check_update(self, previous_updated_at: datetime | None, now: datetime) -> EtrUpdate:
        attempt = _Attempt()
        projections = self._fetch_usable_projections(attempt)
        if projections is None:
            self._log_failure(attempt)
            return EtrUpdate(
                changed=False,
                updated_at=previous_updated_at,
                updated_at_is_fallback=False,
                outcome=attempt.incomplete_outcome(),
            )

        response, fetched = projections
        last_updated_on_etr = self._parser.parse_projections_last_updated(response.text)
        updated_at_is_fallback = False
        if last_updated_on_etr is None:
            self._logger.warning("Could not determine ETR update time. Proceeding with update.")
            last_updated_on_etr = now
            updated_at_is_fallback = True
        changed = previous_updated_at is None or last_updated_on_etr > previous_updated_at
        via = "browser" if isinstance(response, BrowserResponse) else "requests"
        return EtrUpdate(
            changed=changed,
            updated_at=last_updated_on_etr,
            updated_at_is_fallback=updated_at_is_fallback,
            outcome=Delivered(via=via, projections=fetched),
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
