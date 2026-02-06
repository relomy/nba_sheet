from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

import jellyfish

from services.implementations.etr.schema import DictTable
from utils import to_float

ProjectionTable = dict[str, dict[str, Any]]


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
    if fl_set & etr_set:
        return True
    if "G" in fl_set and etr_set & {"PG", "SG"}:
        return True
    if "F" in fl_set and etr_set & {"SF", "PF"}:
        return True
    if "G" in etr_set and fl_set & {"PG", "SG"}:
        return True
    if "F" in etr_set and fl_set & {"SF", "PF"}:
        return True
    return False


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


def _best_matches(
    name_norm: str, candidates: list[dict[str, str]]
) -> list[dict[str, str]]:
    scored = []
    for cand in candidates:
        ratio = jellyfish.jaro_winkler_similarity(name_norm, cand["norm"])
        scored.append({"name": cand["name"], "ratio": round(ratio, 3)})
    scored.sort(key=lambda x: x["ratio"], reverse=True)
    return scored[:3]


def resolve_flabs_names(
    flabs_dict: ProjectionTable,
    data_dict: DictTable,
    alias_path: str,
    unmatched_path: str,
    logger: logging.Logger | None = None,
    fuzzy_threshold: float = 0.85,
) -> ProjectionTable:
    """
    Resolve FantasyLabs names to ETR names via aliases, normalization, and fuzzy matching.

    Unmatched names are written to unmatched_path with candidate matches.
    """
    logger = logger or logging.getLogger(__name__)
    aliases = _load_alias_map(alias_path)

    etr_by_team: dict[str, list[dict[str, str]]] = {}
    etr_all: list[dict[str, str]] = []
    for name, rec in data_dict.items():
        team = str(rec.get("Team", "")).upper()
        pos = str(rec.get("DK Position", ""))
        entry = {"name": name, "norm": _normalize_name(name), "pos": pos}
        etr_by_team.setdefault(team, []).append(entry)
        etr_all.append(entry)

    resolved: ProjectionTable = {}
    unmatched: list[dict[str, Any]] = []

    for fl_name, fl_rec in flabs_dict.items():
        team = str(fl_rec.get("Team", "")).upper()
        fl_pos = str(fl_rec.get("DK Position", ""))
        norm_name = _normalize_name(fl_name)

        resolved_name = None
        reason = None

        if norm_name in aliases:
            resolved_name = aliases[norm_name]
            reason = "alias"
        elif fl_name in data_dict:
            resolved_name = fl_name
            reason = "exact"
        else:
            candidates = etr_by_team.get(team, []) if team else etr_all
            for cand in candidates:
                if cand["norm"] == norm_name:
                    resolved_name = cand["name"]
                    reason = "normalized"
                    break
            if not resolved_name:
                best = None
                for cand in candidates:
                    if not _positions_compatible(fl_pos, cand["pos"]):
                        continue
                    ratio = jellyfish.jaro_winkler_similarity(norm_name, cand["norm"])
                    if best is None or ratio > best[0]:
                        best = (ratio, cand)
                if best and best[0] >= fuzzy_threshold:
                    resolved_name = best[1]["name"]
                    reason = f"fuzzy:{best[0]:.2f}"

        if not resolved_name:
            unmatched.append(
                {
                    "flabs_name": fl_name,
                    "team": team,
                    "position": fl_pos,
                    "candidates": _best_matches(
                        norm_name, etr_by_team.get(team, etr_all)
                    ),
                }
            )
            resolved_name = fl_name

        new_rec = dict(fl_rec)
        if resolved_name != fl_name:
            new_rec["Alias"] = fl_name
        new_rec["Name"] = resolved_name

        existing = resolved.get(resolved_name)
        if existing:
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
        else:
            resolved[resolved_name] = new_rec

        if reason and reason not in ("exact", "normalized"):
            logger.debug(
                "Resolved FLabs name %s → %s via %s.",
                fl_name,
                resolved_name,
                reason,
            )

    if unmatched:
        _write_unmatched(unmatched_path, unmatched)
        logger.warning(
            "Unmatched FLabs players: %d. See %s for review.",
            len(unmatched),
            unmatched_path,
        )

    return resolved
