from __future__ import annotations

import logging
from typing import List, Optional

from nba_sheet.services.implementations.etr.constants import (
    CANONICAL_PREFERRED_HEADERS,
    HEADER_ALIASES,
    POSITION_TEAM_NORMALIZATIONS,
)


def canonicalize_header(text: str) -> str:
    t = (text or "").strip()
    tl = t.lower()
    for canon, variants in HEADER_ALIASES.items():
        if tl == canon.lower() or tl in variants:
            return canon
    return t


def clean_text(node: object) -> str:
    if node is None:
        return ""
    get_text = getattr(node, "get_text", None)
    if callable(get_text):
        return str(get_text(" ", strip=True)).strip()
    return str(node).strip()


def clean_salary(val: str) -> str:
    return (val or "").replace("$", "").replace(",", "").strip()


def normalize_team(val: str) -> str:
    v = (val or "").strip().upper()
    return POSITION_TEAM_NORMALIZATIONS.get(v, v)


def build_canonical_header(present_fields: set[str]) -> List[str]:
    header: List[str] = [h for h in CANONICAL_PREFERRED_HEADERS if h in present_fields]
    header += [h for h in present_fields if h not in set(header)]
    return header


# tiny logging wrappers
def dbg(logger: Optional[logging.Logger], msg: str, *args) -> None:
    if logger is not None:
        logger.debug(msg, *args)


def warn(logger: Optional[logging.Logger], msg: str, *args) -> None:
    if logger is not None:
        logger.warning(msg, *args)


def err(logger: Optional[logging.Logger], msg: str, *args) -> None:
    if logger is not None:
        logger.error(msg, *args)
