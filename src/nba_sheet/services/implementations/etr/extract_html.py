from __future__ import annotations

from typing import List, Optional

from bs4 import BeautifulSoup

from nba_sheet.services.implementations.etr.normalizers import (
    canonicalize_header,
    clean_salary,
    clean_text,
    normalize_team,
)


def extract_html_rows(container: BeautifulSoup) -> Optional[List[List[str]]]:
    """
    Legacy fallback: first <table> (or role=table/grid) inside the projections container.
    Returns [header, *rows] or None.
    """
    table = (
        container.find("table")
        or container.find(attrs={"role": "table"})
        or container.find(attrs={"role": "grid"})
    )
    if not table:
        return None

    headers: List[str] = []
    thead = table.find("thead")
    if thead:
        header_rows = thead.find_all("tr")
        if header_rows:
            hdr_cells = header_rows[-1].find_all(["th", "td"])
            headers = [canonicalize_header(clean_text(c)) for c in hdr_cells]
    if not headers:
        first_row = (
            table.find("tbody").find("tr") if table.find("tbody") else table.find("tr")
        )
        if first_row:
            cols = first_row.find_all(["td", "th"])
            headers = [f"Col{i + 1}" for i in range(len(cols))]

    rows: List[List[str]] = [headers]
    body = table.find("tbody") or table
    for tr in body.find_all("tr"):
        tds = tr.find_all(["td", "th"])
        if not tds:
            continue
        row: List[str] = []
        for td in tds:
            full_name = td.find(class_="full-name")
            row.append(clean_text(full_name) if full_name else clean_text(td))
        if len(row) < len(headers):
            row += [""] * (len(headers) - len(row))
        elif len(row) > len(headers):
            row = row[: len(headers)]
        rows.append(row)

    try:
        if "DK Salary" in rows[0]:
            sidx = rows[0].index("DK Salary")
            for r in rows[1:]:
                r[sidx] = clean_salary(r[sidx])
        if "Team" in rows[0]:
            tidx = rows[0].index("Team")
            for r in rows[1:]:
                r[tidx] = normalize_team(r[tidx])
    except Exception:
        pass

    return rows if len(rows) > 1 else None
