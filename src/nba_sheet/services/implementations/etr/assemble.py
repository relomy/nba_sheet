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

    header = [h if h else f"Col{i + 1}" for i, h in enumerate(data[0])]
    rows = data[1:]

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

    out: Dict[str, Dict[str, str]] = {}
    for row in rows:
        if len(row) < len(cleaned_header):
            row += [""] * (len(cleaned_header) - len(row))
        elif len(row) > len(cleaned_header):
            row = row[: len(cleaned_header)]

        rec = dict(zip(cleaned_header, row))
        name = rec.get("Name") or rec.get("Player") or next(iter(rec.values()), "")
        if not name:
            continue
        out[name] = rec

    return out
