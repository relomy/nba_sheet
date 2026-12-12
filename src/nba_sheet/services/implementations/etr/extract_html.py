from __future__ import annotations

import contextlib

from bs4 import BeautifulSoup

from nba_sheet.services.implementations.etr.normalizers import (
    canonicalize_header,
    clean_salary,
    clean_text,
    normalize_team,
)


def _find_table(container: BeautifulSoup):
    return container.find("table") or container.find(attrs={"role": "table"}) or container.find(attrs={"role": "grid"})


def _extract_headers(table) -> list[str]:
    thead = table.find("thead")
    if thead:
        header_rows = thead.find_all("tr")
        if header_rows:
            hdr_cells = header_rows[-1].find_all(["th", "td"])
            headers = [canonicalize_header(clean_text(c)) for c in hdr_cells]
            if headers:
                return headers

    tbody = table.find("tbody")
    first_row = tbody.find("tr") if tbody else table.find("tr")
    if first_row:
        cols = first_row.find_all(["td", "th"])
        return [f"Col{i + 1}" for i in range(len(cols))]
    return []


def _extract_body_row(tr, headers: list[str]) -> list[str] | None:
    tds = tr.find_all(["td", "th"])
    if not tds:
        return None
    row: list[str] = []
    for td in tds:
        full_name = td.find(class_="full-name")
        row.append(clean_text(full_name) if full_name else clean_text(td))
    if len(row) < len(headers):
        row += [""] * (len(headers) - len(row))
    elif len(row) > len(headers):
        row = row[: len(headers)]
    return row


def _extract_body_rows(table, headers: list[str]) -> list[list[str]]:
    body = table.find("tbody") or table
    rows: list[list[str]] = []
    for tr in body.find_all("tr"):
        row = _extract_body_row(tr, headers)
        if row is not None:
            rows.append(row)
    return rows


def _normalize_html_rows(rows: list[list[str]]) -> None:
    # Best effort: an empty table or a row shorter than the header leaves the rest unnormalised.
    with contextlib.suppress(IndexError):
        if "DK Salary" in rows[0]:
            sidx = rows[0].index("DK Salary")
            for r in rows[1:]:
                r[sidx] = clean_salary(r[sidx])
        if "Team" in rows[0]:
            tidx = rows[0].index("Team")
            for r in rows[1:]:
                r[tidx] = normalize_team(r[tidx])


def extract_html_rows(container: BeautifulSoup) -> list[list[str]] | None:
    """
    Legacy fallback: first <table> (or role=table/grid) inside the projections container.
    Returns [header, *rows] or None.
    """
    table = _find_table(container)
    if not table:
        return None

    headers = _extract_headers(table)
    rows: list[list[str]] = [headers] + _extract_body_rows(table, headers)
    _normalize_html_rows(rows)

    return rows if len(rows) > 1 else None
