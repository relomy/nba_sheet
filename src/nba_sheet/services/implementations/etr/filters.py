from __future__ import annotations

from typing import Dict, List, Tuple

from nba_sheet.services.implementations.etr.constants import (
    DEFAULT_FLAGS,
    PREFERRED_SITES,
    PREFERRED_SLATES,
)
from nba_sheet.services.implementations.etr.normalizers import clean_salary
from nba_sheet.utils import to_float


def filter_and_collapse(
    header: List[str], body: List[List[str]], filter_slates: bool = True
) -> List[List[str]]:
    """
    Filter to DK / MAIN / default rows and collapse to best row per player (by DK Points).
    Returns [header, *filtered_rows].
    """
    idx = {h: i for i, h in enumerate(header)}

    def cell(r: List[str], name: str, default: str = "") -> str:
        i = idx.get(name)
        return r[i] if i is not None and i < len(r) else default

    kept: List[List[str]] = []
    for r in body:
        site = cell(r, "site").strip()
        if site and site not in PREFERRED_SITES:
            continue

        slate = (cell(r, "Slate") or cell(r, "slateName")).strip()
        if filter_slates and slate and PREFERRED_SLATES and slate not in PREFERRED_SLATES:
            continue

        is_default = cell(r, "isDefault")
        if is_default in ("", None):
            scenario = cell(r, "scenario").lower()
            is_def_flag = ("default" in scenario) or (
                "hedged" in scenario and "default" in scenario
            )
        else:
            is_def_flag = is_default in DEFAULT_FLAGS
        if not is_def_flag:
            continue

        # Map fpts -> DK Points if DK Points blank
        if "DK Points" in idx and "fpts" in idx:
            dk_idx = idx["DK Points"]
            fidx = idx["fpts"]
            if (
                dk_idx < len(r)
                and fidx < len(r)
                and not str(r[dk_idx]).strip()
                and str(r[fidx]).strip()
            ):
                r[dk_idx] = r[fidx]

        if "DK Salary" in idx:
            sidx = idx["DK Salary"]
            if sidx < len(r):
                r[sidx] = clean_salary(r[sidx])

        kept.append(r)

    best_by_name: Dict[str, Tuple[float, List[str]]] = {}
    name_col = idx.get("Name") or idx.get("Player") or 0
    points_col = idx.get("DK Points") if "DK Points" in idx else idx.get("fpts")

    for r in kept:
        name = r[name_col] if name_col < len(r) else ""
        score = (
            to_float(r[points_col])
            if points_col is not None and points_col < len(r)
            else 0.0
        )
        if not name:
            continue
        prev = best_by_name.get(name)
        if prev is None or score > prev[0]:
            best_by_name[name] = (score, r)

    return [header] + [tpl[1] for tpl in best_by_name.values()]
