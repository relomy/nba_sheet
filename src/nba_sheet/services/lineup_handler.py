import json
import logging
from typing import Any

from nba_sheet import config as app_config
from nba_sheet.services.player_deltas_service import PlayerDeltas
from nba_sheet.services.types import (
    LineupChange,
    MetricNotificationState,
    NotificationStateByMetric,
    OptimalLineups,
    ProjectionSnapshot,
    StoredLineups,
)
from nba_sheet.utils import to_float

LINEUP_FILE: str = str(app_config.optimized_lineups_path())
logger = logging.getLogger(__name__)


def load_lineups() -> StoredLineups:
    """Load the previous lineups (current snapshots) from persisted lineup state."""
    state = load_notification_state()
    return extract_current_lineups(state)


def save_lineups(lineups: StoredLineups) -> None:
    """Compatibility writer that persists lineups via canonical notification-state schema."""
    state = load_notification_state()
    merged_state = merge_current_lineups_into_state(state, lineups)
    save_notification_state(merged_state)


def _normalize_projection_snapshot(raw_snapshot: Any) -> ProjectionSnapshot | None:
    if not isinstance(raw_snapshot, dict):
        return None
    return {
        name: {"points": to_float(entry.get("points")), "minutes": to_float(entry.get("minutes"))}
        for name, entry in raw_snapshot.items()
        if isinstance(name, str) and isinstance(entry, dict)
    }


def _normalize_metric_state(raw_metric_state: Any) -> MetricNotificationState:
    if not isinstance(raw_metric_state, dict):
        return {
            "current_lineup": {},
            "last_notified_lineup": None,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }

    if "current_lineup" in raw_metric_state:
        current_lineup = raw_metric_state.get("current_lineup")
        current_lineup_dict = current_lineup if isinstance(current_lineup, dict) else {}
        last_notified = raw_metric_state.get("last_notified_lineup")
        if last_notified is not None and not isinstance(last_notified, dict):
            last_notified = None
        return {
            "current_lineup": current_lineup_dict,
            "last_notified_lineup": last_notified,
            "last_notified_projections": _normalize_projection_snapshot(
                raw_metric_state.get("last_notified_projections")
            ),
            "pending_bootstrap_notification": bool(raw_metric_state.get("pending_bootstrap_notification", False)),
        }

    return {
        "current_lineup": raw_metric_state,
        "last_notified_lineup": None,
        "last_notified_projections": None,
        "pending_bootstrap_notification": False,
    }


def load_notification_state() -> NotificationStateByMetric:
    """Load and normalize persisted lineup notification state."""
    try:
        with open(LINEUP_FILE, "r", encoding="utf-8") as file:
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
        normalized[metric] = _normalize_metric_state(raw_metric_state)
    return normalized


def save_notification_state(state: NotificationStateByMetric) -> None:
    """Save canonical lineup notification state."""
    try:
        with open(LINEUP_FILE, "w", encoding="utf-8") as file:
            json.dump(state, file, indent=4)
        logger.info("Lineups successfully saved to %s.", LINEUP_FILE)
    except Exception as e:
        logger.error("Failed to save lineups: %s", e)


def extract_current_lineups(state: NotificationStateByMetric) -> StoredLineups:
    """Extract current lineups by metric from canonical notification state."""
    return {
        metric: metric_state.get("current_lineup", {})
        for metric, metric_state in state.items()
        if metric_state.get("current_lineup") is not None
    }


def merge_current_lineups_into_state(
    state: NotificationStateByMetric, lineups: StoredLineups
) -> NotificationStateByMetric:
    """Merge latest current lineups into canonical state while preserving baseline fields."""
    merged: NotificationStateByMetric = dict(state)
    for metric, lineup in lineups.items():
        existing = state.get(metric)
        last_notified = existing.get("last_notified_lineup") if existing else None
        last_notified_projections = existing.get("last_notified_projections") if existing else None
        pending_bootstrap = bool(existing.get("pending_bootstrap_notification", False)) if existing else False
        merged[metric] = {
            "current_lineup": lineup,
            "last_notified_lineup": last_notified,
            "last_notified_projections": last_notified_projections,
            "pending_bootstrap_notification": pending_bootstrap,
        }
    return merged


def compare_lineups(old_lineups: StoredLineups, new_lineups: OptimalLineups) -> list[LineupChange]:
    """
    Compare old and new lineups and detect changes.

    Args:
        old_lineups (Dict[str, dict]): Previously stored lineups.
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of changes for each metric.
    """
    changes: list[LineupChange] = []
    for metric, new_lineup in new_lineups.items():
        old_lineup = old_lineups.get(metric, {})

        # Extract lineup lists
        old_lineup_players = old_lineup.get("Lineup", [])
        new_lineup_players = new_lineup.get("Lineup", [])

        # Convert to dictionaries for easy lookup
        old_players_dict = {p["Name"]: p for p in old_lineup_players}
        new_players_dict = {p["Name"]: p for p in new_lineup_players}

        # Determine added and removed players
        added = [new_players_dict[name] for name in new_players_dict if name not in old_players_dict]
        removed = [old_players_dict[name] for name in old_players_dict if name not in new_players_dict]

        if added or removed:
            changes.append(
                {
                    "metric": metric,
                    "added": added,
                    "removed": removed,
                    "new_lineup": new_lineup_players,
                    "old_lineup": old_lineup_players,
                }
            )
            logger.info("Lineup changed for '%s'.", metric)
            logger.debug("Added: %s", added)
            logger.debug("Removed: %s", removed)

    return changes


def inject_deltas(new_lineups: OptimalLineups, player_deltas_by_metric: dict[str, dict[str, PlayerDeltas]]) -> None:
    """
    Add delta_points and delta_minutes to each player in the new lineups from that Metric's Player deltas.
    """
    for metric, lineup_data in new_lineups.items():
        players = lineup_data.get("Lineup", [])
        delta_info = player_deltas_by_metric.get(metric, {})
        if players:
            for player in players:
                name = player["Name"]
                deltas = delta_info.get(name)
                if deltas:
                    player["delta_points"] = deltas.points
                    player["delta_minutes"] = deltas.minutes


def _merge_lineups(
    old_lineups: StoredLineups,
    new_lineups: OptimalLineups,
    persist_metrics: set[str] | None = None,
) -> StoredLineups:
    if persist_metrics is None:
        return {**old_lineups, **new_lineups}

    merged = dict(old_lineups)
    for metric in persist_metrics:
        lineup = new_lineups.get(metric)
        if lineup is not None:
            merged[metric] = lineup
    return merged


def process_lineups(new_lineups: OptimalLineups, persist_metrics: set[str] | None = None) -> list[LineupChange]:
    """
    Handle the lineup processing flow.

    Args:
        new_lineups (Dict[str, dict]): Newly generated lineups.

    Returns:
        List[Dict]: A list of detected changes.
    """

    # load previous lineups
    old_lineups = load_lineups()
    changes = compare_lineups(old_lineups, new_lineups)

    # preserve any prior metrics that weren't produced this run (e.g., missing FLabs)
    merged_lineups = _merge_lineups(old_lineups, new_lineups, persist_metrics=persist_metrics)
    save_lineups(merged_lineups)
    return changes
