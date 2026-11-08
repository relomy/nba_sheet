from __future__ import annotations

from typing import Dict, List

from nba_sheet.services.implementations.etr.schema import DictTable


def list_to_dict(data: List[List[str]]) -> DictTable:
    """
    Convert [header, *rows] to { player_name: {col: val} }.
    Pads/trims rows and deduplicates empty header names.
    """
    if not data or not data[0]:
        return {}

    cleaned_header = _unique_header(data[0])
    width = len(cleaned_header)

    out: Dict[str, Dict[str, str]] = {}
    for row in data[1:]:
        row = _fit_row(row, width)
        rec = dict(zip(cleaned_header, row))
        name = rec.get("Name") or rec.get("Player") or next(iter(rec.values()), "")
        if not name:
            continue
        out[name] = rec

    return out


def _unique_header(first_row: List[str]) -> List[str]:
    header = [h if h else f"Col{i + 1}" for i, h in enumerate(first_row)]

    unnamed_counts: Dict[str, int] = {}
    cleaned_header: List[str] = []
    for h in header:
        base = (h or "").strip() or "Unnamed"
        if base not in unnamed_counts:
            unnamed_counts[base] = 1
            cleaned_header.append(base)
        else:
            unnamed_counts[base] += 1
            cleaned_header.append(f"{base}_{unnamed_counts[base]}")
    return cleaned_header


def _fit_row(row: List[str], width: int) -> List[str]:
    """Pad short rows in place (as before) and return a row trimmed to width."""
    if len(row) < width:
        row += [""] * (width - len(row))
    elif len(row) > width:
        return row[:width]
    return row
