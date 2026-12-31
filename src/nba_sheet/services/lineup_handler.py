import json
import logging
from pathlib import Path
from typing import Any, Protocol

from nba_sheet.services.file_handler import atomic_write_text
from nba_sheet.services.types import (
    LineupCheckState,
    MetricNotificationState,
    NotificationStateByMetric,
    ProjectionSnapshot,
)
from nba_sheet.utils import to_float

logger = logging.getLogger(__name__)


def _normalize_projection_snapshot(raw_snapshot: Any) -> ProjectionSnapshot | None:
    if not isinstance(raw_snapshot, dict):
        return None
    return {
        name: {"points": to_float(entry.get("points")), "minutes": to_float(entry.get("minutes"))}
        for name, entry in raw_snapshot.items()
        if isinstance(name, str) and isinstance(entry, dict)
    }


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _normalize_lineup_check(raw: Any) -> LineupCheckState | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("recorded_at"), str):
        return None
    teams, unsent = raw.get("teams"), raw.get("unsent_swaps")
    if not isinstance(unsent, dict) or not isinstance(unsent.get("baseline"), dict):
        unsent = None
    return {
        "recorded_at": raw["recorded_at"],
        "players_changed_at": _optional_str(raw.get("players_changed_at")),
        "teams": [team for team in teams if isinstance(team, str)] if isinstance(teams, list) else [],
        "projections_at": _optional_str(raw.get("projections_at")),
        "unsent_swaps": {
            "baseline": unsent["baseline"],
            "projections": _normalize_projection_snapshot(unsent.get("projections")) or {},
        }
        if unsent
        else None,
        "sent_slate": _optional_str(raw.get("sent_slate")),
    }


def _restore_lineup_check(state: MetricNotificationState, raw: Any) -> None:
    """Only ETR has a Lineup check record, so an absent or unusable one adds no key."""
    if lineup_check := _normalize_lineup_check(raw):
        state["lineup_check"] = lineup_check


def normalize_metric_state(raw_metric_state: Any) -> MetricNotificationState:
    """A Metric's notification state in canonical shape.

    This is the one place the per-Metric state shape and its defaults are declared. Anything that
    is not a dict (including ``None`` for a Metric with no stored state) gives the empty state. A
    dict without ``current_lineup`` is the legacy shape: a bare stored Opto.
    """
    if not isinstance(raw_metric_state, dict):
        raw_metric_state = {}
    elif "current_lineup" not in raw_metric_state:
        raw_metric_state = {"current_lineup": raw_metric_state}

    current_lineup = raw_metric_state.get("current_lineup")
    last_notified = raw_metric_state.get("last_notified_lineup")
    state: MetricNotificationState = {
        "current_lineup": current_lineup if isinstance(current_lineup, dict) else {},
        "last_notified_lineup": last_notified if isinstance(last_notified, dict) else None,
        "last_notified_projections": _normalize_projection_snapshot(raw_metric_state.get("last_notified_projections")),
        "pending_bootstrap_notification": bool(raw_metric_state.get("pending_bootstrap_notification", False)),
        "undelivered": bool(raw_metric_state.get("undelivered", False)),
        "undelivered_debug_note": _optional_str(raw_metric_state.get("undelivered_debug_note")),
    }
    _restore_lineup_check(state, raw_metric_state.get("lineup_check"))
    return state


class NotificationStateStore(Protocol):
    """Where lineup notification state lives between runs."""

    def load(self) -> NotificationStateByMetric: ...

    def save(self, state: NotificationStateByMetric) -> None: ...


class JsonFileNotificationStateStore:
    """Lineup notification state in a JSON file (production: ``optimized_lineups.json``)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> NotificationStateByMetric:
        """Load and normalize persisted lineup notification state, or ``{}`` when there is none."""
        try:
            with open(self.path, encoding="utf-8") as file:
                raw = json.load(file)
        except (FileNotFoundError, json.JSONDecodeError):
            logger.warning("No valid lineups file found. Treating as first run.")
            return {}

        if not isinstance(raw, dict):
            logger.warning("Invalid lineup state shape. Treating as empty state.")
            return {}

        normalized: NotificationStateByMetric = {}
        for metric, raw_metric_state in raw.items():
            if not isinstance(metric, str):
                continue
            normalized[metric] = normalize_metric_state(raw_metric_state)
        return normalized

    def save(self, state: NotificationStateByMetric) -> None:
        """Save canonical lineup notification state. A failed write is logged, then raised."""
        try:
            contents = json.dumps(state, indent=4)
            atomic_write_text(self.path, contents)
        except Exception as e:
            logger.error("Failed to save lineups: %s", e)
            raise
        logger.info("Lineups successfully saved to %s.", self.path)
