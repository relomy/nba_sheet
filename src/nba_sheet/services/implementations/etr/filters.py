from __future__ import annotations

from typing import Dict, List, Tuple

from nba_sheet.services.implementations.etr.constants import (
    DEFAULT_FLAGS,
    PREFERRED_SITES,
    PREFERRED_SLATES,
)
from nba_sheet.services.implementations.etr.normalizers import clean_salary
from nba_sheet.utils import to_float


def _cell(r: List[str], idx: Dict[str, int], name: str, default: str = "") -> str:
    i = idx.get(name)
    return r[i] if i is not None and i < len(r) else default


def _row_is_preferred_site(r: List[str], idx: Dict[str, int]) -> bool:
    site = _cell(r, idx, "site").strip()
    return not site or site in PREFERRED_SITES


def _row_is_preferred_slate(r: List[str], idx: Dict[str, int], filter_slates: bool) -> bool:
    slate = (_cell(r, idx, "Slate") or _cell(r, idx, "slateName")).strip()
    return not (filter_slates and slate and PREFERRED_SLATES and slate not in PREFERRED_SLATES)


def _row_is_default_scenario(r: List[str], idx: Dict[str, int]) -> bool:
    is_default = _cell(r, idx, "isDefault")
    if is_default in ("", None):
        scenario = _cell(r, idx, "scenario").lower()
        return ("default" in scenario) or ("hedged" in scenario and "default" in scenario)
    return is_default in DEFAULT_FLAGS


def _normalize_row(r: List[str], idx: Dict[str, int]) -> None:
    # Map fpts -> DK Points if DK Points blank
    if "DK Points" in idx and "fpts" in idx:
        dk_idx = idx["DK Points"]
        fidx = idx["fpts"]
        if dk_idx < len(r) and fidx < len(r) and not str(r[dk_idx]).strip() and str(r[fidx]).strip():
            r[dk_idx] = r[fidx]

    if "DK Salary" in idx:
        sidx = idx["DK Salary"]
        if sidx < len(r):
            r[sidx] = clean_salary(r[sidx])


def _filter_rows(body: List[List[str]], idx: Dict[str, int], filter_slates: bool) -> List[List[str]]:
    kept: List[List[str]] = []
    for r in body:
        if not _row_is_preferred_site(r, idx):
            continue
        if not _row_is_preferred_slate(r, idx, filter_slates):
            continue
        if not _row_is_default_scenario(r, idx):
            continue
        _normalize_row(r, idx)
        kept.append(r)
    return kept


def _row_value(r: List[str], col: int | None, default: str = "") -> str:
    if col is None or col >= len(r):
        return default
    return r[col]


def _name_column(idx: Dict[str, int]) -> int:
    return idx.get("Name") or idx.get("Player") or 0


def _points_column(idx: Dict[str, int]) -> int | None:
    return idx.get("DK Points") if "DK Points" in idx else idx.get("fpts")


def _collapse_best_per_name(kept: List[List[str]], idx: Dict[str, int]) -> List[List[str]]:
    best_by_name: Dict[str, Tuple[float, List[str]]] = {}
    name_col = _name_column(idx)
    points_col = _points_column(idx)

    for r in kept:
        name = _row_value(r, name_col)
        if not name:
            continue
        score = to_float(_row_value(r, points_col, "0"))
        prev = best_by_name.get(name)
        if prev is None or score > prev[0]:
            best_by_name[name] = (score, r)

    return [tpl[1] for tpl in best_by_name.values()]


def filter_and_collapse(header: List[str], body: List[List[str]], filter_slates: bool = True) -> List[List[str]]:
    """
    Filter to DK / MAIN / default rows and collapse to best row per player (by DK Points).
    Returns [header, *filtered_rows].
    """
    idx = {h: i for i, h in enumerate(header)}
    kept = _filter_rows(body, idx, filter_slates)
    return [header] + _collapse_best_per_name(kept, idx)
