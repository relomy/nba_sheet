from __future__ import annotations

import json
from typing import Dict, List, Optional, Set

from bs4 import BeautifulSoup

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

    pass


def extract_json_rows(soup: BeautifulSoup, logger=None) -> Optional[List[List[str]]]:
    """
    JSON-first path:
    1) Parse window.PROJECTION_DATASET_<id> = JSON.parse(`...`)
    2) Fallback: generic scan for dicts with 'players' | 'rows' | 'data': [ {...} ]
    Returns [header, *rows] with canonicalized columns or None.
    """
    scripts = soup.find_all("script")

    # Priority: explicit dataset
    for s in scripts:
        txt = s.string or s.get_text()
        if not txt:
            continue
        m = PROJECTION_DATASET_RE.search(txt)
        if not m:
            continue
        try:
            raw = m.group(1)
            blob = json.loads(raw)
        except Exception:
            continue

        players = blob.get("rows")

        # early exit if ETR hasn't published projections yet
        if isinstance(players, list) and len(players) == 1 and "message" in players[0]:
            msg = players[0]["message"]
            if logger:
                logger.info(f"ETR projections not yet available: {msg}")
            raise ProjectionsNotAvailable(msg)

        if (
            not isinstance(players, list)
            or not players
            or not isinstance(players[0], dict)
        ):
            continue

        present: Set[str] = set()
        for p in players[:200]:
            for k in p.keys():
                present.add(SOURCE_TO_CANON.get(k, canonicalize_header(k)))

        header = build_canonical_header(present)
        rows: List[List[str]] = [header]
        for p in players:
            rec: Dict[str, object] = {
                SOURCE_TO_CANON.get(k, canonicalize_header(k)): p[k] for k in p.keys()
            }
            if (
                "YPosition" in header
                and "YPosition" not in rec
                and "DK Position" in rec
            ):
                rec["YPosition"] = rec["DK Position"]
            if "DK Salary" in rec:
                rec["DK Salary"] = clean_salary(str(rec["DK Salary"]))
            if "Team" in rec:
                rec["Team"] = normalize_team(str(rec["Team"]))
            if "DK Points" not in rec and "fpts" in p:
                rec["DK Points"] = p["fpts"]
            rows.append([str(rec.get(col, "")) for col in header])
        return rows

    # Fallback: generic scan
    candidates: List[dict] = []
    for s in scripts:
        txt = s.string or s.get_text()
        if not txt:
            continue
        if not any(
            k in txt for k in ('"players"', '"rows"', '"projections"', '"data"')
        ):
            continue
        try:
            candidates.append(json.loads(txt))
        except Exception:
            import re as _re

            m = _re.search(r"(\{.*\})", txt, flags=_re.S)
            if m:
                try:
                    candidates.append(json.loads(m.group(1)))
                except Exception:
                    pass

    for blob in candidates:
        players = None
        if isinstance(blob, dict):
            for k in ("players", "rows", "data"):
                val = blob.get(k)
                if isinstance(val, list) and val and isinstance(val[0], dict):
                    players = val
                    break
            if players is None:

                def find_players(obj: object):
                    if isinstance(obj, dict):
                        for v in obj.values():
                            found = find_players(v)
                            if found is not None:
                                return found
                    elif isinstance(obj, list):
                        if (
                            obj
                            and isinstance(obj[0], dict)
                            and any(
                                key in obj[0].keys()
                                for key in ("name", "player", "team")
                            )
                        ):
                            return obj
                        for v in obj:
                            found = find_players(v)
                            if found is not None:
                                return found
                    return None

                players = find_players(blob)

        if (
            not players
            or not isinstance(players, list)
            or not isinstance(players[0], dict)
        ):
            continue

        key_pool: Set[str] = set()
        for p in players[:200]:
            key_pool.update(p.keys())

        canon_keys: Dict[str, str] = {k: canonicalize_header(k) for k in key_pool}
        present = set(canon_keys.values())
        header = build_canonical_header(present)

        rows: List[List[str]] = [header]
        for p in players:
            row: List[str] = []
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

        try:
            if "DK Salary" in header:
                sidx = header.index("DK Salary")
                for r in rows[1:]:
                    r[sidx] = clean_salary(r[sidx])
            if "Team" in header:
                tidx = header.index("Team")
                for r in rows[1:]:
                    r[tidx] = normalize_team(r[tidx])
            if "fpts" in header:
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
        except Exception as ex:
            warn(logger, "Failed generic fpts→DK Points mapping: %s", ex)

        return rows

    return None
