from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, cast

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.types import (
    EtrExposureRow,
    TopNCooldownState,
    TopNStabilizationState,
    TopNStructureNotificationState,
    TopNStructureSnapshot,
)

logger = logging.getLogger(__name__)


def _to_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(float(value.strip()))
        except ValueError:
            return default
    return default


def _to_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def _to_str(value: object, default: str = "") -> str:
    if value is None:
        return default
    return str(value)


def _parse_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.strip())
    except ValueError:
        return None


def _normalize_str_list(raw: object) -> list[str]:
    if not isinstance(raw, list):
        return []
    normalized: list[str] = []
    for item in raw:
        if item is None:
            continue
        text = str(item).strip()
        if text:
            normalized.append(text)
    return normalized


def _default_exposure_row() -> EtrExposureRow:
    return {
        "name": "",
        "team": "",
        "position": "",
        "appearances": 0,
        "exposure_pct": 0.0,
        "avg_points": 0.0,
    }


def _normalize_exposure_row(raw: object) -> EtrExposureRow | None:
    if not isinstance(raw, dict):
        return None
    row = _default_exposure_row()
    raw_dict = cast(dict[str, Any], raw)

    row["name"] = _to_str(raw_dict.get("name"))
    row["team"] = _to_str(raw_dict.get("team"))
    row["position"] = _to_str(raw_dict.get("position"))
    row["appearances"] = _to_int(raw_dict.get("appearances"))
    row["exposure_pct"] = _to_float(raw_dict.get("exposure_pct"))
    row["avg_points"] = _to_float(raw_dict.get("avg_points"))
    return row


def default_topn_snapshot() -> TopNStructureSnapshot:
    return {
        "requested_count": 0,
        "found_count": 0,
        "min_lineup_diff": 0,
        "must_have_min_appearances": 0,
        "core_locks": [],
        "must_haves": [],
        "strong_pool": [],
        "exposures": [],
    }


def normalize_topn_snapshot(raw_snapshot: object) -> TopNStructureSnapshot:
    snapshot = default_topn_snapshot()
    if not isinstance(raw_snapshot, dict):
        return snapshot
    raw_dict = cast(dict[str, Any], raw_snapshot)

    snapshot["requested_count"] = _to_int(raw_dict.get("requested_count"))
    snapshot["found_count"] = _to_int(raw_dict.get("found_count"))
    snapshot["min_lineup_diff"] = _to_int(raw_dict.get("min_lineup_diff"))
    snapshot["must_have_min_appearances"] = _to_int(raw_dict.get("must_have_min_appearances"))
    snapshot["core_locks"] = _normalize_str_list(raw_dict.get("core_locks"))
    snapshot["must_haves"] = _normalize_str_list(raw_dict.get("must_haves"))
    snapshot["strong_pool"] = _normalize_str_list(raw_dict.get("strong_pool"))
    exposures_raw = raw_dict.get("exposures")
    if isinstance(exposures_raw, list):
        snapshot["exposures"] = [
            row for row in (_normalize_exposure_row(item) for item in exposures_raw) if row is not None
        ]
    return snapshot


def default_stabilization_state() -> TopNStabilizationState:
    return {
        "snapshot": None,
        "started_at": None,
        "fingerprint": None,
        "run_count": 0,
    }


def normalize_stabilization_state(raw_state: object) -> TopNStabilizationState:
    state = default_stabilization_state()
    if not isinstance(raw_state, dict):
        return state
    raw_dict = cast(dict[str, Any], raw_state)

    snapshot = raw_dict.get("snapshot")
    state["snapshot"] = normalize_topn_snapshot(snapshot) if isinstance(snapshot, dict) else None
    state["started_at"] = _parse_datetime(raw_dict.get("started_at"))
    fingerprint = raw_dict.get("fingerprint")
    state["fingerprint"] = _to_str(fingerprint) if fingerprint is not None else None
    state["run_count"] = _to_int(raw_dict.get("run_count"))
    return state


def default_cooldown_state() -> TopNCooldownState:
    return {
        "snapshot": None,
        "until": None,
    }


def normalize_cooldown_state(raw_state: object) -> TopNCooldownState:
    state = default_cooldown_state()
    if not isinstance(raw_state, dict):
        return state
    raw_dict = cast(dict[str, Any], raw_state)

    snapshot = raw_dict.get("snapshot")
    state["snapshot"] = normalize_topn_snapshot(snapshot) if isinstance(snapshot, dict) else None
    state["until"] = _parse_datetime(raw_dict.get("until"))
    return state


def default_notification_state() -> TopNStructureNotificationState:
    return {
        "last_sent_topn_snapshot": default_topn_snapshot(),
        "last_topn_alert_sent_at": None,
        "pending_stabilization": default_stabilization_state(),
        "deferred_cooldown": default_cooldown_state(),
    }


def normalize_notification_state(raw_state: object) -> TopNStructureNotificationState:
    state = default_notification_state()
    if not isinstance(raw_state, dict):
        return state
    raw_dict = cast(dict[str, Any], raw_state)

    last_snapshot = raw_dict.get("last_sent_topn_snapshot")
    state["last_sent_topn_snapshot"] = (
        normalize_topn_snapshot(last_snapshot) if isinstance(last_snapshot, dict) else default_topn_snapshot()
    )
    state["last_topn_alert_sent_at"] = _parse_datetime(raw_dict.get("last_topn_alert_sent_at"))
    state["pending_stabilization"] = normalize_stabilization_state(raw_dict.get("pending_stabilization"))
    state["deferred_cooldown"] = normalize_cooldown_state(raw_dict.get("deferred_cooldown"))
    return state


def _to_jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _to_jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_to_jsonable(item) for item in value]
    return value


class TopNNotificationStateStore(Protocol):
    """Where Top-N notification state lives between runs."""

    def load(self) -> TopNStructureNotificationState: ...

    def save(self, state: TopNStructureNotificationState) -> None: ...


class JsonFileTopNNotificationStateStore:
    """Top-N notification state in a JSON file (production: ``topn_notification_state.json``)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> TopNStructureNotificationState:
        """Load and normalize persisted Top-N state, or the default state when there is none."""
        try:
            with open(self.path, "r", encoding="utf-8") as file:
                raw_state = json.load(file)
        except (FileNotFoundError, json.JSONDecodeError, TypeError, ValueError):
            logger.warning("No valid Top-N notification state found. Treating as first run.")
            return default_notification_state()

        return normalize_notification_state(raw_state)

    def save(self, state: TopNStructureNotificationState) -> None:
        """Save canonical Top-N state. A failed write is logged, then raised."""
        try:
            payload = json.dumps(_to_jsonable(normalize_notification_state(state)), indent=4)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(self.path, payload)
            logger.info("Top-N notification state successfully saved to %s.", self.path)
        except Exception as exc:  # pragma: no cover - defensive logging path
            logger.error("Failed to save Top-N notification state: %s", exc)
            raise
