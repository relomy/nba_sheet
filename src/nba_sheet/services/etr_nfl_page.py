"""Describe an ETR NFL page that carried no DraftKings projections, without logging its content."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, classify_etr_page
from nba_sheet.services.implementations.etr.parser import EtrParser

logger = logging.getLogger(__name__)

_TITLE_LIMIT = 200


@dataclass(frozen=True)
class EtrPage:
    """A fetched ETR page: its text, HTTP status and final URL."""

    text: str
    status: int
    url: str


def _has_login_form(soup: BeautifulSoup) -> bool:
    return soup.find(id="user_login") is not None or any(
        urlsplit(str(form.get("action") or "")).path.endswith("wp-login.php") for form in soup.find_all("form")
    )


def _has_logout_link(soup: BeautifulSoup) -> bool:
    for link in soup.find_all("a", href=True):
        target = urlsplit(str(link["href"]))
        if target.path.endswith("wp-login.php") and "logout" in parse_qs(target.query).get("action", []):
            return True
    return False


def _display_url(raw: str) -> str:
    try:
        parts = urlsplit(raw)
    except ValueError:
        return "<unparseable>"
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}{parts.path}"


def _page_facts(page: EtrPage, source: str) -> str:
    soup = BeautifulSoup(page.text, "html.parser")
    title = re.sub(r"\s+", " ", soup.title.get_text() if soup.title else "").strip()[:_TITLE_LIMIT]
    url = _display_url(page.url)
    return (
        f"ETR NFL page facts: source={source} status={page.status} url={url} title={title!r} "
        f"length={len(page.text)} login_form={_has_login_form(soup)} logout_link={_has_logout_link(soup)}"
    )


def handle_unparsed_page(page: EtrPage, source: str, *, missing_dataset: bool) -> bool | None:
    """Log why a page without DraftKings projections failed to parse; None when the parse error should raise.

    Otherwise the fetch ends quietly: True when ETR says nothing is published yet, False when the cause is unknown.
    """
    if EtrParser().is_not_published(page.text):
        logger.info(_page_facts(page, source))
        logger.info("ETR NFL %s projections are not published yet", source)
        return True
    if not missing_dataset:
        return None
    logger.info(_page_facts(page, source))
    if classify_etr_page(page.text) != EtrPageCategory.SIGN_IN_REQUIRED:
        return None
    logger.warning("ETR NFL %s fetch skipped: no DraftKings projections found, cause unknown", source)
    return False
