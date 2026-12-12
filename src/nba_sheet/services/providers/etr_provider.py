from __future__ import annotations

import logging
import math
from datetime import UTC, datetime
from typing import cast

import requests
from playwright.sync_api import Error as PlaywrightError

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
from nba_sheet.services.implementations.etr_service import EtrService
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

    def _fetch_html_with_browser(self) -> str | None:
        try:
            lock = acquire_lock(LOCK_PATH)
            if lock is None:
                self._logger.info("Another ETR browser login is running; skipping browser fallback.")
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

    def _fetch_requests_response(self) -> requests.Response | None:
        if not getattr(self._etr_service, "is_logged_in", True):
            return None
        try:
            response = self._etr_service.get(ETR_PROJECTIONS_URL)
            if getattr(response, "status_code", 200) == 200:
                return response
            self._logger.warning("ETR projection request returned HTTP %s.", response.status_code)
        except requests.RequestException as exc:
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
        if html is not None:
            self._failures[source] = (classify_etr_page(html, cf_mitigated).value, f"source={source}")

    def _fetch_usable_projections(self) -> tuple[requests.Response | BrowserResponse, ProviderFetchResult] | None:
        response: requests.Response | BrowserResponse | None = self._fetch_requests_response()
        fetched = None
        if response is not None:
            fetched = self._usable_result(response.text, _cf_mitigated(response), source="requests")
        if fetched is None:
            self._logger.info("ETR requests path supplied no usable projections; trying Chromium.")
            html = self._fetch_html_with_browser()
            response = BrowserResponse(text=html) if html is not None else None
            fetched = self._usable_result(html)
        return (response, fetched) if response is not None and fetched is not None else None

    @property
    def failure_category(self) -> str | None:
        """The last fetch's failure category; None after a success or a lock-held skip."""
        failure = self._failures.get("browser") or self._failures.get("requests")
        return failure[0] if failure is not None else None

    def _log_failure(self) -> None:
        failure = self._failures.get("browser") or self._failures.get("requests")
        if failure is not None:
            self._logger.warning("ETR fetch failed: category=%s %s", *failure)

    def check_update(self, previous_updated_at: datetime | None) -> ProviderUpdate:
        self._failures.clear()
        projections = self._fetch_usable_projections()
        if projections is None:
            self._log_failure()
            return ProviderUpdate(
                changed=False,
                updated_at=previous_updated_at,
                metadata={"response": None},
            )

        response, fetched = projections
        last_updated_on_etr = self._parser.parse_projections_last_updated(response.text)
        updated_at_is_fallback = False
        if last_updated_on_etr is None:
            self._logger.warning("Could not determine ETR update time. Proceeding with update.")
            last_updated_on_etr = datetime.now(UTC)
            updated_at_is_fallback = True
        changed = previous_updated_at is None or last_updated_on_etr > previous_updated_at
        return ProviderUpdate(
            changed=changed,
            updated_at=last_updated_on_etr,
            metadata={"response": response, "projections": fetched},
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
