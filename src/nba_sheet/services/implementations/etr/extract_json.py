from __future__ import annotations

import json
import re as _re

from bs4 import BeautifulSoup, Comment

from nba_sheet.services.implementations.etr.constants import (
    PROJECTION_DATASET_RE,
    SOURCE_TO_CANON,
)
from nba_sheet.services.implementations.etr.normalizers import (
    build_canonical_header,
    canonicalize_header,
    clean_salary,
    normalize_team,
    warn,
)


class ProjectionsNotAvailable(Exception):
    """ETR projections message-only payload (no data yet)."""


def _script_text(script) -> str:
    return script.string or script.get_text()


def _dataset_header(players: list[dict]) -> list[str]:
    present: set[str] = set()
    for p in players[:200]:
        for k in p:
            present.add(SOURCE_TO_CANON.get(k, canonicalize_header(k)))
    return build_canonical_header(present)


def _dataset_record(p: dict, header: list[str]) -> dict[str, object]:
    rec: dict[str, object] = {SOURCE_TO_CANON.get(k, canonicalize_header(k)): p[k] for k in p}
    if "YPosition" in header and "YPosition" not in rec and "DK Position" in rec:
        rec["YPosition"] = rec["DK Position"]
    if "DK Salary" in rec:
        rec["DK Salary"] = clean_salary(str(rec["DK Salary"]))
    if "Team" in rec:
        rec["Team"] = normalize_team(str(rec["Team"]))
    if "DK Points" not in rec and "fpts" in p:
        rec["DK Points"] = p["fpts"]
    return rec


def _build_dataset_rows(players: list[dict]) -> list[list[str]]:
    header = _dataset_header(players)
    rows: list[list[str]] = [header]
    for p in players:
        rec = _dataset_record(p, header)
        rows.append([str(rec.get(col, "")) for col in header])
    return rows


def _extract_from_dataset_script(txt: str, logger) -> list[list[str]] | None:
    m = PROJECTION_DATASET_RE.search(txt)
    if not m:
        return None
    try:
        encoded_string = m.group("string")
        payload = json.loads(encoded_string) if encoded_string is not None else m.group("template")
        blob = json.loads(payload)
    except (ValueError, TypeError):  # JSONDecodeError is a ValueError; a missing group gives None -> TypeError
        return None

    players = blob.get("rows")

    if not isinstance(players, list) or not players or not isinstance(players[0], dict):
        return None

    if len(players) == 1 and "message" in players[0]:
        msg = players[0]["message"]
        if logger:
            logger.info(f"ETR projections not yet available: {msg}")
        raise ProjectionsNotAvailable(msg)

    return _build_dataset_rows(players)


def _extract_via_dataset(scripts, logger) -> list[list[str]] | None:
    for s in scripts:
        txt = _script_text(s)
        if not txt:
            continue
        rows = _extract_from_dataset_script(txt, logger)
        if rows is not None:
            return rows
    return None


def _parse_candidate_blob(txt: str) -> dict | None:
    try:
        return json.loads(txt)
    except ValueError:
        m = _re.search(r"(\{.*\})", txt, flags=_re.DOTALL)
        if not m:
            return None
        try:
            return json.loads(m.group(1))
        except ValueError:
            return None


def _collect_candidates(scripts) -> list[dict]:
    candidates: list[dict] = []
    for s in scripts:
        txt = _script_text(s)
        if not txt:
            continue
        if not any(k in txt for k in ('"players"', '"rows"', '"projections"', '"data"')):
            continue
        blob = _parse_candidate_blob(txt)
        if blob is not None:
            candidates.append(blob)
    return candidates


def _looks_like_players_list(obj: list) -> bool:
    return bool(obj) and isinstance(obj[0], dict) and any(key in obj[0] for key in ("name", "player", "team"))


def _search_children(children) -> list | None:
    for v in children:
        found = _find_players_list(v)
        if found is not None:
            return found
    return None


def _find_players_list(obj: object) -> list | None:
    if isinstance(obj, dict):
        return _search_children(obj.values())
    if isinstance(obj, list):
        if _looks_like_players_list(obj):
            return obj
        return _search_children(obj)
    return None


def _players_from_blob(blob: dict) -> list | None:
    for k in ("players", "rows", "data"):
        val = blob.get(k)
        if isinstance(val, list) and val and isinstance(val[0], dict):
            return val
    return _find_players_list(blob)


def _build_generic_rows(players: list) -> tuple[list[str], list[list[str]]]:
    key_pool: set[str] = set()
    for p in players[:200]:
        key_pool.update(p.keys())

    canon_keys: dict[str, str] = {k: canonicalize_header(k) for k in key_pool}
    present = set(canon_keys.values())
    header = build_canonical_header(present)

    rows: list[list[str]] = [header]
    for p in players:
        row: list[str] = []
        for col in header:
            val: object = ""
            for orig, canon in canon_keys.items():
                if canon == col and orig in p:
                    val = p[orig]
                    break
            if isinstance(val, (dict, list)):
                val = json.dumps(val, separators=(",", ":"))
            row.append(str(val) if val is not None else "")
        rows.append(row)
    return header, rows


def _map_fpts_to_dk_points(header: list[str], rows: list[list[str]]) -> None:
    if "fpts" not in header:
        return
    fidx = header.index("fpts")
    if "DK Points" not in header:
        header.append("DK Points")
        dk_idx = len(header) - 1
        for r in rows[1:]:
            r.append("")
    else:
        dk_idx = header.index("DK Points")
    for r in rows[1:]:
        if not str(r[dk_idx]).strip() and str(r[fidx]).strip():
            r[dk_idx] = r[fidx]


def _apply_generic_postprocessing(header: list[str], rows: list[list[str]], logger) -> None:
    try:
        if "DK Salary" in header:
            sidx = header.index("DK Salary")
            for r in rows[1:]:
                r[sidx] = clean_salary(r[sidx])
        if "Team" in header:
            tidx = header.index("Team")
            for r in rows[1:]:
                r[tidx] = normalize_team(r[tidx])
        _map_fpts_to_dk_points(header, rows)
    except (IndexError, ValueError) as ex:
        warn(logger, "Failed generic fpts→DK Points mapping: %s", ex)


def _extract_via_generic_scan(scripts, logger) -> list[list[str]] | None:
    for blob in _collect_candidates(scripts):
        players = _players_from_blob(blob) if isinstance(blob, dict) else None
        if not players or not isinstance(players, list) or not isinstance(players[0], dict):
            continue

        header, rows = _build_generic_rows(players)
        _apply_generic_postprocessing(header, rows, logger)
        return rows

    return None


def _commented_dataset_scripts(soup: BeautifulSoup) -> list:
    """Script tags that sit inside HTML comments and mention PROJECTION_DATASET_."""
    found: list = []
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        if "PROJECTION_DATASET_" in comment:
            found.extend(BeautifulSoup(str(comment), "html.parser").find_all("script"))
    return found


def extract_json_rows(soup: BeautifulSoup, logger=None) -> list[list[str]] | None:
    """
    JSON-first path:
    1) Parse window.PROJECTION_DATASET_<id> = JSON.parse(...) string literals
    2) Scan live scripts for generic JSON, then look for commented datasets
    Returns [header, *rows] with canonicalized columns or None.
    """
    scripts = soup.find_all("script")

    rows = _extract_via_dataset(scripts, logger)
    if rows is not None:
        return rows

    generic_rows = _extract_via_generic_scan(scripts, logger)
    if generic_rows and {"Name", "DK Points"}.issubset(generic_rows[0]):
        return generic_rows

    # The browser-rendered page can keep the dataset script inside an HTML comment.
    return _extract_via_dataset(_commented_dataset_scripts(soup), logger) or generic_rows
