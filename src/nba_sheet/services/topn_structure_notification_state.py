from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from nba_sheet import config as app_config
from nba_sheet.services.types import (
    EtrExposureRow,
    LineupEntry,
    LineupResult,
    TopNCooldownState,
    TopNStabilizationState,
    TopNStructureNotificationState,
    TopNStructureSnapshot,
)

logger = logging.getLogger(__name__)

TOPN_NOTIFICATION_STATE_FILE_OVERRIDE: Path | None = None


def _topn_notification_state_file_path() -> Path:
    if TOPN_NOTIFICATION_STATE_FILE_OVERRIDE is not None:
        return TOPN_NOTIFICATION_STATE_FILE_OVERRIDE
    return app_config.topn_notification_state_path()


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


def _default_lineup_entry() -> LineupEntry:
    return {
        "Name": "",
        "Position": "",
        "Team": "",
        "Salary": 0,
        "Minutes": 0.0,
        "Eligible": "",
        "Game": "",
        "Tipoff (ET)": "",
        "TipoffUtc": "",
        "TipoffSortKey": "",
        "DK Points": 0.0,
        "ETR DK Points": 0.0,
        "FL DK Points": 0.0,
        "Averaged DK Points": 0.0,
    }


def _normalize_lineup_entry(raw: object) -> LineupEntry | None:
    if not isinstance(raw, dict):
        return None
    entry = _default_lineup_entry()
    raw_dict = cast(dict[str, Any], raw)

    entry["Name"] = _to_str(raw_dict.get("Name"))
    entry["Position"] = _to_str(raw_dict.get("Position"))
    entry["Team"] = _to_str(raw_dict.get("Team"))
    entry["Salary"] = _to_int(raw_dict.get("Salary"))
    entry["Minutes"] = _to_float(raw_dict.get("Minutes"))
    entry["Eligible"] = _to_str(raw_dict.get("Eligible"))
    entry["Game"] = _to_str(raw_dict.get("Game"))
    entry["Tipoff (ET)"] = _to_str(raw_dict.get("Tipoff (ET)"))
    entry["TipoffUtc"] = _to_str(raw_dict.get("TipoffUtc"))
    entry["TipoffSortKey"] = _to_str(raw_dict.get("TipoffSortKey"))
    entry["DK Points"] = _to_float(raw_dict.get("DK Points"))
    entry["ETR DK Points"] = _to_float(raw_dict.get("ETR DK Points"))
    entry["FL DK Points"] = _to_float(raw_dict.get("FL DK Points"))
    entry["Averaged DK Points"] = _to_float(raw_dict.get("Averaged DK Points"))
    return entry


def _default_lineup_result() -> LineupResult:
    return {
        "Lineup": [],
        "Total Salary": 0,
        "Total DK Points": 0.0,
        "Total ETR DK Points": 0.0,
        "Total FL DK Points": 0.0,
        "Total Averaged DK Points": 0.0,
    }


def _normalize_lineup_result(raw: object) -> LineupResult:
    result = _default_lineup_result()
    if not isinstance(raw, dict):
        return result
    raw_dict = cast(dict[str, Any], raw)

    lineup_raw = raw_dict.get("Lineup")
    lineup: list[LineupEntry] = []
    if isinstance(lineup_raw, list):
        lineup = [player for player in (_normalize_lineup_entry(item) for item in lineup_raw) if player is not None]
    result["Lineup"] = lineup
    result["Total Salary"] = _to_int(raw_dict.get("Total Salary"))
    result["Total DK Points"] = _to_float(raw_dict.get("Total DK Points"))
    result["Total ETR DK Points"] = _to_float(raw_dict.get("Total ETR DK Points"))
    result["Total FL DK Points"] = _to_float(raw_dict.get("Total FL DK Points"))
    result["Total Averaged DK Points"] = _to_float(raw_dict.get("Total Averaged DK Points"))
    return result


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
        "ranked_lineups": [],
        "warning": None,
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
        snapshot["exposures"] = [row for row in (_normalize_exposure_row(item) for item in exposures_raw) if row is not None]
    ranked_raw = raw_dict.get("ranked_lineups")
    if isinstance(ranked_raw, list):
        snapshot["ranked_lineups"] = [_normalize_lineup_result(lineup) for lineup in ranked_raw if isinstance(lineup, dict)]
    warning = raw_dict.get("warning")
    snapshot["warning"] = _to_str(warning) if warning is not None else None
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
    state["last_sent_topn_snapshot"] = normalize_topn_snapshot(last_snapshot) if isinstance(last_snapshot, dict) else default_topn_snapshot()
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


def load_notification_state() -> TopNStructureNotificationState:
    try:
        with open(_topn_notification_state_file_path(), "r", encoding="utf-8") as file:
            raw_state = json.load(file)
    except (FileNotFoundError, json.JSONDecodeError, TypeError, ValueError):
        logger.warning("No valid Top-N notification state found. Treating as first run.")
        return default_notification_state()

    return normalize_notification_state(raw_state)


def save_notification_state(state: TopNStructureNotificationState) -> None:
    try:
        payload = json.dumps(_to_jsonable(normalize_notification_state(state)), indent=4)
        state_path = _topn_notification_state_file_path()
        state_path.parent.mkdir(parents=True, exist_ok=True)
        with open(state_path, "w", encoding="utf-8") as file:
            file.write(payload)
        logger.info("Top-N notification state successfully saved to %s.", state_path)
    except Exception as exc:  # pragma: no cover - defensive logging path
        logger.error("Failed to save Top-N notification state: %s", exc)
