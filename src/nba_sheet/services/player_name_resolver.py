from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import jellyfish

from nba_sheet.services.types import ProjectionRecord, ProjectionTable
from nba_sheet.utils import to_float


def _normalize_name(value: str) -> str:
    if not value:
        return ""
    lowered = value.lower().strip()
    lowered = re.sub(r"[.,'\"()-]", " ", lowered)
    lowered = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", lowered)
    lowered = re.sub(r"\s+", " ", lowered)
    return lowered.strip()


def _position_set(value: str) -> set[str]:
    if not value:
        return set()
    parts = [p.strip().upper() for p in re.split(r"[\\/\\s]+", value) if p.strip()]
    return set(parts)


def _positions_compatible(fl_pos: str, etr_pos: str) -> bool:
    fl_set = _position_set(fl_pos)
    etr_set = _position_set(etr_pos)
    if not fl_set or not etr_set:
        return True
    return bool(fl_set & etr_set) or _broad_position_match(fl_set, etr_set) or _broad_position_match(etr_set, fl_set)


def _broad_position_match(broad: set[str], other: set[str]) -> bool:
    """A G or F in `broad` matches the guard or forward positions in `other`."""
    if "G" in broad and other & {"PG", "SG"}:
        return True
    return "F" in broad and bool(other & {"SF", "PF"})


def _load_alias_map(path: str) -> dict[str, str]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (json.JSONDecodeError, OSError):
        return {}
    aliases: dict[str, str] = {}
    for key, value in data.items():
        aliases[_normalize_name(key)] = str(value)
    return aliases


def _write_unmatched(path: str, unmatched: list[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8") as file:
        json.dump(unmatched, file, indent=2)


def _best_matches(name_norm: str, candidates: list[dict[str, str]]) -> list[dict[str, str | float]]:
    scored = []
    for cand in candidates:
        ratio = jellyfish.jaro_winkler_similarity(name_norm, cand["norm"])
        scored.append({"name": cand["name"], "ratio": round(ratio, 3)})
    scored.sort(key=lambda x: x["ratio"], reverse=True)
    return scored[:3]


def _build_etr_index(data_dict: ProjectionTable) -> tuple[dict[str, list[dict[str, str]]], list[dict[str, str]]]:
    etr_by_team: dict[str, list[dict[str, str]]] = {}
    etr_all: list[dict[str, str]] = []
    for name, rec in data_dict.items():
        team = str(rec.get("Team", "")).upper()
        pos = str(rec.get("DK Position", ""))
        entry = {"name": name, "norm": _normalize_name(name), "pos": pos}
        etr_by_team.setdefault(team, []).append(entry)
        etr_all.append(entry)
    return etr_by_team, etr_all


def _find_normalized_match(norm_name: str, candidates: list[dict[str, str]]) -> str | None:
    for cand in candidates:
        if cand["norm"] == norm_name:
            return cand["name"]
    return None


def _find_fuzzy_match(
    norm_name: str, fl_pos: str, candidates: list[dict[str, str]], fuzzy_threshold: float
) -> tuple[str, str] | None:
    best = None
    for cand in candidates:
        if not _positions_compatible(fl_pos, cand["pos"]):
            continue
        ratio = jellyfish.jaro_winkler_similarity(norm_name, cand["norm"])
        if best is None or ratio > best[0]:
            best = (ratio, cand)
    if best and best[0] >= fuzzy_threshold:
        return best[1]["name"], f"fuzzy:{best[0]:.2f}"
    return None


def _resolve_single_name(
    fl_name: str,
    fl_rec: ProjectionRecord,
    aliases: dict[str, str],
    data_dict: ProjectionTable,
    etr_by_team: dict[str, list[dict[str, str]]],
    etr_all: list[dict[str, str]],
    fuzzy_threshold: float,
) -> tuple[str | None, str | None, str, str, str]:
    """Returns (resolved_name, reason, team, fl_pos, norm_name)."""
    team = str(fl_rec.get("Team", "")).upper()
    fl_pos = str(fl_rec.get("DK Position", ""))
    norm_name = _normalize_name(fl_name)

    if norm_name in aliases:
        return aliases[norm_name], "alias", team, fl_pos, norm_name
    if fl_name in data_dict:
        return fl_name, "exact", team, fl_pos, norm_name

    candidates = etr_by_team.get(team, []) if team else etr_all
    normalized_match = _find_normalized_match(norm_name, candidates)
    if normalized_match:
        return normalized_match, "normalized", team, fl_pos, norm_name

    fuzzy_match = _find_fuzzy_match(norm_name, fl_pos, candidates, fuzzy_threshold)
    if fuzzy_match:
        return fuzzy_match[0], fuzzy_match[1], team, fl_pos, norm_name

    return None, None, team, fl_pos, norm_name


def _merge_resolved(
    resolved: ProjectionTable, resolved_name: str, new_rec: ProjectionRecord, logger: logging.Logger
) -> None:
    existing = resolved.get(resolved_name)
    if not existing:
        resolved[resolved_name] = new_rec
        return
    existing_points = to_float(existing.get("DK Points", 0.0))
    new_points = to_float(new_rec.get("DK Points", 0.0))
    if new_points > existing_points:
        resolved[resolved_name] = new_rec
        logger.debug(
            "FLabs duplicate resolved name %s; kept higher DK Points (%s > %s).",
            resolved_name,
            new_points,
            existing_points,
        )


def _report_unmatched(unmatched: list[dict[str, Any]], unmatched_path: str | None, logger: logging.Logger) -> None:
    if not (unmatched and unmatched_path):
        return
    _write_unmatched(unmatched_path, unmatched)
    logger.warning(
        "Unmatched FLabs players: %d. See %s for review.",
        len(unmatched),
        unmatched_path,
    )


def resolve_flabs_names(
    flabs_dict: ProjectionTable,
    data_dict: ProjectionTable,
    alias_path: str,
    unmatched_path: str | None,
    logger: logging.Logger | None = None,
    fuzzy_threshold: float = 0.85,
) -> ProjectionTable:
    """
    Resolve FantasyLabs names to ETR names via aliases, normalization, and fuzzy matching.

    Unmatched names are written to unmatched_path with candidate matches. With no unmatched_path
    nothing is written.
    """
    logger = logger or logging.getLogger(__name__)
    aliases = _load_alias_map(alias_path)
    etr_by_team, etr_all = _build_etr_index(data_dict)

    resolved: ProjectionTable = {}
    unmatched: list[dict[str, Any]] = []

    for fl_name, fl_rec in flabs_dict.items():
        resolved_name, reason, team, fl_pos, norm_name = _resolve_single_name(
            fl_name, fl_rec, aliases, data_dict, etr_by_team, etr_all, fuzzy_threshold
        )

        if not resolved_name:
            unmatched.append(
                {
                    "flabs_name": fl_name,
                    "team": team,
                    "position": fl_pos,
                    "candidates": _best_matches(norm_name, etr_by_team.get(team, etr_all)),
                }
            )
            resolved_name = fl_name

        new_rec = fl_rec.copy()
        if resolved_name != fl_name:
            new_rec["Alias"] = fl_name
        new_rec["Name"] = resolved_name

        _merge_resolved(resolved, resolved_name, new_rec, logger)

        if reason and reason not in ("exact", "normalized"):
            logger.debug(
                "Resolved FLabs name %s → %s via %s.",
                fl_name,
                resolved_name,
                reason,
            )

    _report_unmatched(unmatched, unmatched_path, logger)

    return resolved
