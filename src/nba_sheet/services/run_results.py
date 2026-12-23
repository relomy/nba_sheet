"""The pipeline run's saved results, which the uploader builds the browser snapshot from.

One local JSON file, replaced atomically. Datetimes are tagged so timezone-aware values round-trip
exactly; everything else is plain JSON, so a missing ownership (``None``) stays distinct from a real 0.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.types import EtrTopNAnalysis, LineupResult, ProjectionTable, TeamTipoffs

RUN_RESULTS_VERSION = 1
_DATETIME_TAG = "__datetime__"


class RunResultsError(Exception):
    """The saved results are missing, unreadable, or of a newer format."""


@dataclass(frozen=True)
class RunResults:
    """What the browser snapshot is built from, as of one pipeline run."""

    etr_table: ProjectionTable
    etr_opto: LineupResult | None
    topn_analysis: EtrTopNAnalysis | None
    etr_updated_at: datetime | None
    etr_updated_at_is_fallback: bool
    team_tipoffs: TeamTipoffs
    captured_at: datetime


def _encode(value: object) -> Any:
    if isinstance(value, datetime):
        return {_DATETIME_TAG: value.isoformat()}
    raise TypeError(f"Cannot save {type(value).__name__} in run results")


def _decode(obj: dict[str, Any]) -> Any:
    if set(obj) == {_DATETIME_TAG}:
        return datetime.fromisoformat(obj[_DATETIME_TAG])
    return obj


def save_run_results(path: str | Path, results: RunResults) -> None:
    payload = {
        "version": RUN_RESULTS_VERSION,
        "etr_table": results.etr_table,
        "etr_opto": results.etr_opto,
        "topn_analysis": results.topn_analysis,
        "etr_updated_at": results.etr_updated_at,
        "etr_updated_at_is_fallback": results.etr_updated_at_is_fallback,
        "team_tipoffs": results.team_tipoffs,
        "captured_at": results.captured_at,
    }
    atomic_write_text(path, json.dumps(payload, ensure_ascii=False, default=_encode) + "\n")


def load_run_results(path: str | Path) -> RunResults:
    """Load saved results; fields an older file lacks are unknown (None or empty), never zero.

    A missing fallback flag reads as a fallback, so unknown freshness never publishes.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise RunResultsError(f"run_results_missing path={path}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise RunResultsError(f"run_results_unreadable error={error}") from error
    try:
        data = json.loads(text, object_hook=_decode)
        return _from_payload(data)
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise RunResultsError(f"run_results_unreadable error={error!r}") from error


def _from_payload(data: Any) -> RunResults:
    if not isinstance(data, dict):
        raise TypeError("not an object")
    version = data.get("version")
    if not isinstance(version, int) or version < 1 or version > RUN_RESULTS_VERSION:
        raise ValueError(f"unsupported version {version!r}")
    captured_at = data["captured_at"]
    if not isinstance(captured_at, datetime):
        raise TypeError("captured_at is not a time")
    fallback = data.get("etr_updated_at_is_fallback")
    return RunResults(
        etr_table=data.get("etr_table") or {},
        etr_opto=data.get("etr_opto"),
        topn_analysis=data.get("topn_analysis"),
        etr_updated_at=data.get("etr_updated_at"),
        etr_updated_at_is_fallback=fallback if isinstance(fallback, bool) else True,
        team_tipoffs=data.get("team_tipoffs") or {},
        captured_at=captured_at,
    )
