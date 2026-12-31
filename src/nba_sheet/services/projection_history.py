"""Keeps one copy of each distinct ETR NBA projection update, with the ETR Opto built from it.

One gzipped JSON file per update, never deleted or replaced (docs/outputs.md#projection-history). This is ETR's
paid data: it stays on the machine that runs the pipeline.
"""

from __future__ import annotations

import contextlib
import gzip
import hashlib
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from nba_sheet.services.browser_snapshot import (
    EASTERN,
    SLATE_NAME,
    add_tipoffs,
    salaried_pool_players,
    slate_start_of,
    utc_iso,
)
from nba_sheet.services.metrics import ETR
from nba_sheet.services.run_results import RunResults
from nba_sheet.services.types import LineupResult

PROJECTION_HISTORY_VERSION = 1


def save_projection_copy(
    directory: Path, results: RunResults, *, required_players: list[str], ignored_players: list[str]
) -> Path | None:
    """Save the run's projections and ETR Opto; None when this update already has a copy or the pool is empty.

    ``results`` must hold a table fetched from ETR in this run. Raises when the copy cannot be written.
    """
    players = [player for player, _is_source_id in salaried_pool_players(results.etr_table)]
    if not players:
        return None
    updated_at = None if results.etr_updated_at_is_fallback else results.etr_updated_at
    # Named before the game starts are added: those come from the NBA schedule, not from ETR's update.
    target = _new_copy_path(directory, updated_at, players)
    if target is None:
        return None
    add_tipoffs(players, results.team_tipoffs)
    document = {
        "version": PROJECTION_HISTORY_VERSION,
        "slate": _slate(slate_start_of(players, results.team_tipoffs)),
        "etrUpdatedAt": utc_iso(updated_at) if updated_at else None,
        "fetchedAt": utc_iso(results.captured_at),
        "players": players,
        "lineup": _lineup(results.etr_opto, {player["name"]: player["id"] for player in players}),
        "requiredPlayers": required_players,
        "ignoredPlayers": ignored_players,
    }
    text = json.dumps(document, ensure_ascii=False, separators=(",", ":"))
    _write_atomically(target, gzip.compress(text.encode("utf-8")))
    return target


def _new_copy_path(directory: Path, updated_at: datetime | None, players: list[dict[str, Any]]) -> Path | None:
    """Where this update's copy goes; None when it already has one."""
    digest = _digest(players)
    if updated_at is None:
        # Without ETR's time only the content can tell whether this update already has a copy.
        saved = any(directory.glob(f"*_{digest}.json.gz"))
        return None if saved else directory / f"unknown_{digest}.json.gz"
    target = directory / f"{updated_at.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}_{digest}.json.gz"
    return None if target.exists() else target


def _slate(first_tipoff: datetime | None) -> dict[str, str | None]:
    return {
        "name": SLATE_NAME,
        "date": first_tipoff.astimezone(EASTERN).date().isoformat() if first_tipoff else None,
        "firstTipoff": utc_iso(first_tipoff) if first_tipoff else None,
    }


def _digest(players: list[dict[str, Any]]) -> str:
    """Identifies the update's content, whatever order ETR listed the players in."""
    rows = sorted(json.dumps(player, sort_keys=True) for player in players)
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()[:12]


def _lineup(etr_opto: LineupResult | None, ids_by_name: dict[str, str]) -> dict[str, Any] | None:
    if not etr_opto or not etr_opto.get("Lineup"):
        return None
    names_and_slots = [(entry.get("Name", ""), entry.get("Position", "")) for entry in etr_opto.get("Lineup", [])]
    return {
        "picks": [{"slot": slot, "playerId": ids_by_name.get(name), "name": name} for name, slot in names_and_slots],
        "points": etr_opto.get(f"Total {ETR.key}"),
        "salary": etr_opto.get("Total Salary"),
    }


def _write_atomically(target: Path, contents: bytes) -> None:
    """Like ``atomic_write_text``, with a temp file of its own: overlapping runs can save the same update."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f"{target.name}.", suffix=".tmp")
    try:
        with open(fd, "wb") as file:
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        with contextlib.suppress(OSError):  # best-effort cleanup; the original error is re-raised
            os.unlink(tmp_name)
        raise
