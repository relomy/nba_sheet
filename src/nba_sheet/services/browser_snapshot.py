"""Build the browser snapshot (docs/browser-snapshot.md) from a run's ETR data. Pure: no I/O.

The inputs are a frozen dataclass; the output stays a JSON-shaped dict because it is the wire
document the browser parses (web/src/snapshot.ts), serialized as-is by ``snapshot_json``.
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from nba_sheet.services.browser_snapshot_checks import ROSTER_SIZE, self_check
from nba_sheet.services.implementations.etr.constants import PREFERRED_SITES
from nba_sheet.services.implementations.optimizer import SALARY_CAP
from nba_sheet.services.metrics import ETR
from nba_sheet.services.projections.parsing import parse_metric, parse_salary_int_optional
from nba_sheet.services.types import EtrTopNAnalysis, LineupResult, ProjectionRecord, ProjectionTable, TeamTipoffs
from nba_sheet.utils import to_float

SLATE_NAME = "NBA Main"
SOURCE_NAME = "ETR"
EASTERN = ZoneInfo("America/New_York")

logger = logging.getLogger(__name__)

BrowserSnapshot = dict[str, Any]
IdScheme = Literal["source", "derived"]


@dataclass(frozen=True)
class BrowserSnapshotInputs:
    """The run's data a browser snapshot is built from."""

    etr_table: ProjectionTable
    etr_opto: LineupResult | None
    etr_updated_at: datetime | None
    team_tipoffs: TeamTipoffs
    now: datetime
    etr_updated_at_is_fallback: bool = False
    topn_analysis: EtrTopNAnalysis | None = None


def _utc_iso(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"Snapshot timestamps must be timezone-aware: {value!r}")
    return value.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"['.]", "", ascii_text)).strip("-")


def derived_player_id(name: str, team: str) -> str:
    """Fallback player ID derived from the normalized name plus team."""
    return f"{_slug(name)}-{_slug(team)}"


def _positions(record: ProjectionRecord) -> list[str]:
    # Same eligibility rule as the lineup code: ETR eligibility first, then DK position.
    source = str(record.get("YPosition") or record.get("DK Position") or "")
    return [part.strip().upper() for part in source.split("/") if part.strip()]


def _source_player_id(record: ProjectionRecord) -> str | None:
    # ETR's misnamed `slateId` is a per-player ID; only DK rows carry a numeric one.
    if str(record.get("site", "")).strip() not in PREFERRED_SITES:
        return None
    value = str(record.get("slateId", "")).strip()
    return value if re.fullmatch(r"[0-9]+", value) else None


def _ownership(record: ProjectionRecord) -> float | None:
    """ETR's ownership in percentage points; None when it gave none or the value is not 0-100."""
    if record.get("DK Own Missing"):
        return None
    value = to_float(record.get("DK Own"), default=None)
    return value if value is not None and 0 <= value <= 100 else None


def _pool_player(name: str, record: ProjectionRecord) -> tuple[dict[str, Any], bool]:
    """The snapshot player for a record, and whether its ID is ETR's source ID."""
    team = str(record.get("Team", "")).strip()
    source_id = _source_player_id(record)
    player = {
        "id": source_id or derived_player_id(name, team),
        "name": name,
        "team": team,
        "positions": _positions(record),
        "salary": parse_salary_int_optional(record.get("DK Salary", "0")),
        "projection": parse_metric(record.get(ETR.projection_field, 0.0)),
        "minutes": parse_metric(record.get("Minutes", 0.0)),
    }
    ownership = _ownership(record)
    if ownership is not None:
        player["ownership"] = ownership
    return player, source_id is not None


def _pool(etr_table: ProjectionTable) -> tuple[list[dict[str, Any]], IdScheme]:
    """The salaried players and the snapshot's ID scheme; skips on a duplicate ID."""
    pooled = _salaried_pool_players(etr_table)
    _require_unique_ids(pooled)
    id_scheme: IdScheme = "source" if any(is_source_id for _player, is_source_id in pooled) else "derived"
    return [player for player, _is_source_id in pooled], id_scheme


def _salaried_pool_players(etr_table: ProjectionTable) -> list[tuple[dict[str, Any], bool]]:
    pooled = [_pool_player(str(record.get("Name") or key), record) for key, record in etr_table.items()]
    return [(player, is_source_id) for player, is_source_id in pooled if player["salary"] > 0]


def _require_unique_ids(pooled: list[tuple[dict[str, Any], bool]]) -> None:
    seen: set[str] = set()
    for player, is_source_id in pooled:
        if player["id"] in seen:
            reason = "duplicate_source_player_id" if is_source_id else "duplicate_player_id"
            raise _Skip(f"{reason} id={player['id']}")
        seen.add(player["id"])


def _recommendation(etr_opto: LineupResult, ids_by_name: dict[str, str]) -> dict[str, Any]:
    picks = [
        {"playerId": ids_by_name.get(str(entry.get("Name", "")), ""), "slot": str(entry.get("Position", ""))}
        for entry in etr_opto.get("Lineup", [])
    ]
    return {
        "picks": picks,
        "points": float(etr_opto.get(f"Total {ETR.key}", 0.0)),
        "salary": int(etr_opto.get("Total Salary", 0)),
    }


def _checked_top_lineups(analysis: EtrTopNAnalysis, ids_by_name: dict[str, str]) -> tuple[int, dict[str, int]]:
    """The found count and each pooled player's appearances; raises when the analysis is malformed or inconsistent."""
    count = analysis["found_count"]
    appearances = {
        ids_by_name[row["name"]]: row["appearances"] for row in analysis["exposures"] if row["name"] in ids_by_name
    }
    if type(count) is not int or count <= 0:
        raise ValueError("found_count must be a positive whole number")
    if not all(type(n) is int and 0 <= n <= count for n in appearances.values()):
        raise ValueError("appearances must be whole numbers from 0 to found_count")
    return count, appearances


def _top_lineups(analysis: EtrTopNAnalysis | None, ids_by_name: dict[str, str]) -> dict[str, Any]:
    """The snapshot's ``topLineups`` entry (count, and each pooled player's appearances), or {} when there is nothing valid.

    Best-effort: the optional data never stops the snapshot, so a malformed analysis is logged and left out.
    """
    if not analysis or analysis.get("found_count") == 0:
        return {}
    try:
        count, appearances = _checked_top_lineups(analysis, ids_by_name)
    except (KeyError, TypeError, ValueError):
        logger.warning("BROWSER_SNAPSHOT_TOP_LINEUPS_SKIPPED reason=invalid_analysis")
        return {}
    return {"topLineups": {"count": count, "appearances": appearances}}


def _add_tipoffs(players: list[dict[str, Any]], team_tipoffs: TeamTipoffs) -> None:
    """Gives each player whose team has a known tip-off that time as UTC; the rest carry none."""
    for player in players:
        tip = team_tipoffs.get(player["team"].upper())
        if tip is not None:
            player["tipoff"] = _utc_iso(tip)


def _slate_start(players: list[dict[str, Any]], team_tipoffs: TeamTipoffs) -> datetime | None:
    tips = [team_tipoffs[team] for team in {p["team"].upper() for p in players} if team in team_tipoffs]
    return min(tips, default=None)


def snapshot_json(snapshot: BrowserSnapshot) -> str:
    """The snapshot file's text: stable key order, UTF-8 names kept readable, trailing newline."""
    return json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n"


def build_browser_snapshot(inputs: BrowserSnapshotInputs, *, salary_cap: int = SALARY_CAP) -> BrowserSnapshot | None:
    """Map the run's ETR table and ETR Opto to a browser snapshot.

    Returns None, logging ``BROWSER_SNAPSHOT_SKIPPED reason=<reason>``, when no truthful snapshot can be built.
    """
    try:
        return _build(inputs, salary_cap)
    except _Skip as skip:
        logger.warning("BROWSER_SNAPSHOT_SKIPPED reason=%s", skip)
        return None


class _Skip(Exception):
    """A snapshot skip reason."""


def _build(inputs: BrowserSnapshotInputs, salary_cap: int) -> BrowserSnapshot:
    etr_updated_at, etr_opto = inputs.etr_updated_at, inputs.etr_opto
    if etr_updated_at is None:
        raise _Skip("no_etr_update_time")
    if not etr_opto or not etr_opto.get("Lineup"):
        raise _Skip("no_etr_opto")
    players, id_scheme = _pool(inputs.etr_table)
    if len(players) < ROSTER_SIZE:
        raise _Skip(f"pool_too_small players={len(players)}")
    _add_tipoffs(players, inputs.team_tipoffs)
    slate_start = _slate_start(players, inputs.team_tipoffs)
    if slate_start is None:
        raise _Skip("no_tipoffs")
    slate_day = slate_start.astimezone(EASTERN).date().isoformat()
    ids_by_name = {player["name"]: player["id"] for player in players}
    recommendation = _recommendation(etr_opto, ids_by_name)
    failed_check = self_check(players, recommendation, salary_cap)
    if failed_check:
        raise _Skip(f"self_check_failed check={failed_check}")
    return {
        "schemaVersion": 1,
        "snapshotId": f"draftkings-classic-{_slug(SLATE_NAME)}-{slate_day}",
        "idScheme": id_scheme,
        "slate": {
            "name": SLATE_NAME,
            "date": _utc_iso(slate_start),
            "site": "DraftKings",
            "contestType": "Classic",
            "salaryCap": salary_cap,
        },
        "source": {"name": SOURCE_NAME, "updatedAt": _utc_iso(etr_updated_at)},
        "capturedAt": _utc_iso(inputs.now),
        "metric": ETR.key,
        "players": players,
        "recommendation": recommendation,
        **_top_lineups(inputs.topn_analysis, ids_by_name),
    }
