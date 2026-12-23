"""The NFL publisher's saved rows, which the uploader builds the dashboard's NFL files from.

One local JSON file per source, replaced atomically. ``players`` holds every field ETR sent for each
DraftKings row, so the builder can add a column without a new fetch.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from nba_sheet.services.file_handler import atomic_write_text

NFL_SAVED_VERSION = 1

logger = logging.getLogger(__name__)


class NflSavedError(Exception):
    """The saved rows are missing, unreadable, or of a newer format."""


@dataclass(frozen=True)
class NflSaved:
    source: str
    time: datetime
    players: list[dict]


def save_nfl_rows(
    path: str | Path,
    source: str,
    time: datetime,
    players: list[dict],
    write: Callable[[str | Path, str], None] = atomic_write_text,
) -> None:
    """Save one source's rows with ``write``; a failure is logged and never reaches the caller."""
    payload = {
        "version": NFL_SAVED_VERSION,
        "source": source,
        "time": time.astimezone(UTC).isoformat(),
        "players": players,
    }
    try:
        write(path, json.dumps(payload, ensure_ascii=False) + "\n")
    except Exception:
        logger.exception("NFL_SAVE_FAILED source=%s path=%s", source, path)
        return
    logger.info("NFL_SAVED source=%s players=%d path=%s", source, len(players), path)


def load_nfl_rows(path: str | Path, source: str) -> NflSaved:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise NflSavedError(f"nfl_saved_missing path={path}") from error
    except (OSError, UnicodeDecodeError) as error:
        raise NflSavedError(f"nfl_saved_unreadable error={error}") from error
    try:
        return _from_payload(json.loads(text), source)
    except (ValueError, TypeError, KeyError) as error:
        raise NflSavedError(f"nfl_saved_unreadable error={error!r}") from error


def _checked_players(value: object) -> list[dict]:
    if not isinstance(value, list) or not value or not all(isinstance(p, dict) for p in value):
        raise ValueError("players is not a non-empty list of objects")
    return value


def _from_payload(data: object, source: str) -> NflSaved:
    if not isinstance(data, dict):
        raise TypeError("not an object")
    version = data.get("version")
    if not isinstance(version, int) or not 1 <= version <= NFL_SAVED_VERSION:
        raise ValueError(f"unsupported version {version!r}")
    if data.get("source") != source:
        raise ValueError(f"wrong source {data.get('source')!r}")
    time = datetime.fromisoformat(data["time"])
    if time.utcoffset() is None:
        raise ValueError("time lacks a UTC offset")
    return NflSaved(source, time, _checked_players(data["players"]))
