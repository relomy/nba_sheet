from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, cast

from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_notification_state
from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.lineup_comparison_identity import lineups_effectively_same, lineups_have_same_players
from nba_sheet.services.lineup_handler import NotificationStateStore, compare_lineups, inject_deltas
from nba_sheet.services.metrics import AVERAGED, ETR, FL, METRICS
from nba_sheet.services.player_deltas_service import PlayerDeltas, build_projection_snapshot, compute_player_deltas
from nba_sheet.services.topn_structure_notifications import decide_topn_structure_notification
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    LineupChange,
    LineupResult,
    NotificationStateByMetric,
    NotifyLineups,
    OptimalLineups,
    ProjectionSnapshot,
    ProjectionTable,
    StoredLineups,
)


@dataclass(frozen=True)
class MetricDecision:
    notify: bool
    reason: str
    set_pending_bootstrap: bool = False
    clear_pending_bootstrap: bool = False


ZERO_DELTA_EPSILON = 1e-9


def _should_notify_metric(
    *,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool = False,
) -> MetricDecision:
    if not players_changed:
        if baseline_total is None and pending_bootstrap_notification and notifications_enabled:
            return MetricDecision(notify=True, reason="bootstrap", clear_pending_bootstrap=True)
        return MetricDecision(notify=False, reason="same_players")

    if baseline_total is None:
        if notifications_enabled:
            return MetricDecision(notify=True, reason="bootstrap", clear_pending_bootstrap=True)
        return MetricDecision(notify=False, reason="bootstrap_pending_disabled", set_pending_bootstrap=True)

    if not notifications_enabled:
        return MetricDecision(notify=False, reason="notifications_disabled")

    if abs(new_total - baseline_total) > threshold:
        return MetricDecision(notify=True, reason="threshold_exceeded")

    return MetricDecision(notify=False, reason="under_threshold")


def _to_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return default
    return default


def _metric_total(lineup: LineupResult | None, metric: str) -> float:
    if not lineup:
        return 0.0
    total_key = f"Total {metric}"
    if total_key in lineup:
        return _to_float(lineup.get(total_key))
    players = lineup.get("Lineup", [])
    total = 0.0
    for player in players:
        total += _to_float(player.get(metric))
    return total


def _log_topn_structure_decision(logger: logging.Logger, *, action: str, reasons: list[str]) -> None:
    reason_text = ",".join(reasons) if reasons else "none"
    logger.info("Top-N structure notification decision: action=%s reasons=%s", action, reason_text)


def _is_valid_topn_analysis_payload(payload: object) -> bool:
    if not isinstance(payload, dict):
        return False

    normalized = topn_notification_state.normalize_topn_snapshot(payload)
    requested_count = int(normalized.get("requested_count", 0))
    found_count = int(normalized.get("found_count", 0))
    min_lineup_diff = int(normalized.get("min_lineup_diff", 0))
    if requested_count <= 0:
        return False
    if found_count < 0:
        return False
    if min_lineup_diff < 0:
        return False

    return True


def _dispatch_metric_notifications(
    metric: str,
    metric_changes: list[LineupChange],
    notify_lineups: NotifyLineups,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    flabs_status: str,
    now: datetime,
    bot: WebhookSender,
    send_notifications: bool,
    logger: logging.Logger,
    notification_prefix: str | None = None,
    no_change_message: str | None = None,
) -> None:
    if metric_changes:
        if notify_lineups.get(metric, True):
            notifications = generate_compact_change_notifications(
                metric_changes,
                required_players=required_players,
                ignored_players=ignored_players,
                constraint_conflicts=constraint_conflicts,
                etr_last_updated=etr_last_updated,
                flabs_last_updated=flabs_last_updated,
                flabs_status=flabs_status,
                now=now,
            )
            for notification in notifications:
                rendered = notification
                if notification_prefix:
                    rendered = f"{notification_prefix}\n\n{notification}"
                logger.info(rendered)
                if send_notifications:
                    bot.send_message(rendered)
                else:
                    logger.info("Notifications disabled; would send %s lineup update.", metric)
        return
    if no_change_message and notify_lineups.get(metric, True):
        logger.info(no_change_message)


def _build_no_change_messages(etr_data_available: bool, combined_dict: ProjectionTable) -> dict[str, str]:
    no_change_messages: dict[str, str] = {}
    if etr_data_available:
        no_change_messages[ETR.key] = f"No changes detected in the optimized lineups for {ETR.key}."
    if combined_dict:
        no_change_messages[AVERAGED.key] = f"No changes detected in the optimized lineups for {AVERAGED.key}."
    return no_change_messages


def _projection_snapshots(
    etr_dict: ProjectionTable | None, flabs_dict: ProjectionTable | None, combined_dict: ProjectionTable
) -> dict[str, ProjectionSnapshot]:
    """Snapshot each Metric's full projection table using that Metric's Projection field."""
    tables = {ETR.key: etr_dict or {}, FL.key: flabs_dict or {}, AVERAGED.key: combined_dict}
    return {metric.key: build_projection_snapshot(tables[metric.key], metric.projection_field) for metric in METRICS}


def _rendered_baseline_lineup(metric_state: dict) -> LineupResult | None:
    """A Metric's baseline Opto for the rendered total change and added/removed.

    That is its last notified Opto. Before its first notification there is none, so a bootstrap
    message compares against the previous run's Opto instead.
    """
    return metric_state.get("last_notified_lineup") or metric_state.get("current_lineup") or None


def _rendered_baseline_lineups(state: NotificationStateByMetric) -> StoredLineups:
    return {
        metric: baseline
        for metric, metric_state in state.items()
        if (baseline := _rendered_baseline_lineup(cast(dict, metric_state)))
    }


def _player_deltas_by_metric(
    optimal_lineups: OptimalLineups,
    state: NotificationStateByMetric,
    snapshots: dict[str, ProjectionSnapshot],
) -> dict[str, dict[str, PlayerDeltas]]:
    deltas_by_metric: dict[str, dict[str, PlayerDeltas]] = {}
    for metric in optimal_lineups:
        metric_state = state.get(metric)
        baseline = metric_state.get("last_notified_projections") if metric_state else None
        deltas_by_metric[metric] = compute_player_deltas(snapshots.get(metric, {}), baseline)
    return deltas_by_metric


def _get_or_init_metric_state(state: dict, metric: str) -> dict:
    metric_state = state.get(
        metric,
        {
            "current_lineup": {},
            "last_notified_lineup": None,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        },
    )
    state[metric] = metric_state
    return metric_state


def _decide_metric(
    metric: str,
    metric_state: dict,
    old_players: list,
    new_players: list,
    new_lineup: LineupResult,
    notify_lineups: NotifyLineups,
    send_notifications: bool,
    lineup_notification_delta_threshold: float,
    logger: logging.Logger,
) -> tuple[MetricDecision, float | None, bool]:
    players_changed = not lineups_have_same_players(old_players, new_players)
    notifications_enabled = bool(send_notifications and notify_lineups.get(metric, True))
    baseline_lineup = metric_state.get("last_notified_lineup")
    baseline_total = _metric_total(baseline_lineup, metric) if baseline_lineup else None
    new_total = _metric_total(new_lineup, metric)
    delta_total = (new_total - baseline_total) if baseline_total is not None else None
    decision = _should_notify_metric(
        players_changed=players_changed,
        baseline_total=baseline_total,
        new_total=new_total,
        threshold=lineup_notification_delta_threshold,
        notifications_enabled=notifications_enabled,
        pending_bootstrap_notification=bool(metric_state.get("pending_bootstrap_notification", False)),
    )
    if players_changed and delta_total is not None:
        logger.info(
            "Lineup notification delta decision for %s: baseline=%.2f, new=%.2f, delta=%+.2f, "
            "threshold=%.2f, notify=%s, reason=%s.",
            metric,
            baseline_total,
            new_total,
            delta_total,
            lineup_notification_delta_threshold,
            decision.notify,
            decision.reason,
        )
    return decision, delta_total, notifications_enabled


def _log_threshold_exceeded(
    metric: str, delta_total: float | None, lineup_notification_delta_threshold: float, logger: logging.Logger
) -> None:
    if delta_total is not None:
        logger.info(
            "Sending lineup notification for %s: |delta|=%.2f > threshold=%.2f.",
            metric,
            abs(delta_total),
            lineup_notification_delta_threshold,
        )


def _is_force_debug_send(decision: MetricDecision, delta_total: float | None, notifications_enabled: bool) -> bool:
    return (
        decision.reason == "under_threshold"
        and delta_total is not None
        and abs(delta_total) > ZERO_DELTA_EPSILON
        and notifications_enabled
    )


def _build_debug_prefix(
    metric: str, delta_total: float | None, lineup_notification_delta_threshold: float, logger: logging.Logger
) -> str:
    delta_abs = abs(delta_total) if delta_total is not None else 0.0
    notification_prefix = (
        "DEBUG: Sent despite delta threshold "
        f"(|delta|={delta_abs:.2f} <= threshold={lineup_notification_delta_threshold:.2f}); "
        "this would normally be suppressed."
    )
    logger.info(
        "Sending debug visibility lineup notification for %s: |delta|=%.2f <= threshold=%.2f.",
        metric,
        delta_abs,
        lineup_notification_delta_threshold,
    )
    return notification_prefix


def _log_no_change_message(
    metric: str, decision: MetricDecision, no_change_messages: dict[str, str], notify_lineups: NotifyLineups, logger
) -> None:
    message = no_change_messages.get(metric)
    if message and notify_lineups.get(metric, True) and decision.reason == "same_players":
        logger.info(message)


def _resolve_skip(
    metric: str,
    decision: MetricDecision,
    delta_total: float | None,
    notifications_enabled: bool,
    no_change_messages: dict[str, str],
    notify_lineups: NotifyLineups,
    lineup_notification_delta_threshold: float,
    logger: logging.Logger,
) -> tuple[bool, str | None]:
    """Returns (skip, notification_prefix)."""
    if decision.notify:
        if decision.reason == "threshold_exceeded":
            _log_threshold_exceeded(metric, delta_total, lineup_notification_delta_threshold, logger)
        return False, None

    if _is_force_debug_send(decision, delta_total, notifications_enabled):
        return False, _build_debug_prefix(metric, delta_total, lineup_notification_delta_threshold, logger)

    _log_no_change_message(metric, decision, no_change_messages, notify_lineups, logger)
    return True, None


def _build_metric_changes(
    metric: str,
    changes_by_metric: dict[str, LineupChange],
    baseline_players: list,
    new_players: list,
    optimal_lineups: OptimalLineups,
    player_deltas: dict[str, PlayerDeltas],
) -> list[LineupChange]:
    metric_change = changes_by_metric.get(metric)
    if metric_change is None:
        metric_change = {
            "metric": metric,
            "added": [],
            "removed": [],
            "new_lineup": new_players,
            "old_lineup": baseline_players,
        }
    metric_change["player_deltas"] = player_deltas
    metric_changes: list[LineupChange] = [cast(LineupChange, metric_change)]

    if metric == AVERAGED.key:
        same_as_etr = False
        etr_lineup = optimal_lineups.get(ETR.key, {}).get("Lineup", [])
        if etr_lineup and new_players:
            same_as_etr = lineups_effectively_same(etr_lineup, new_players)
        for change in metric_changes:
            change["same_as_etr"] = same_as_etr

    return metric_changes


def _process_metric(
    *,
    metric: str,
    new_lineup: LineupResult,
    projection_snapshot: ProjectionSnapshot,
    player_deltas: dict[str, PlayerDeltas],
    state: dict,
    changes_by_metric: dict[str, LineupChange],
    optimal_lineups: OptimalLineups,
    notify_lineups: NotifyLineups,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    flabs_status: str,
    now: datetime,
    bot: WebhookSender,
    send_notifications: bool,
    lineup_notification_delta_threshold: float,
    no_change_messages: dict[str, str],
    logger: logging.Logger,
) -> None:
    metric_state = _get_or_init_metric_state(state, metric)
    old_players = metric_state.get("current_lineup", {}).get("Lineup", [])
    baseline_players = (_rendered_baseline_lineup(metric_state) or {}).get("Lineup", [])
    new_players = new_lineup.get("Lineup", [])

    decision, delta_total, notifications_enabled = _decide_metric(
        metric,
        metric_state,
        old_players,
        new_players,
        new_lineup,
        notify_lineups,
        send_notifications,
        lineup_notification_delta_threshold,
        logger,
    )

    metric_state["current_lineup"] = new_lineup
    if decision.set_pending_bootstrap:
        metric_state["pending_bootstrap_notification"] = True
    if decision.clear_pending_bootstrap:
        metric_state["pending_bootstrap_notification"] = False

    skip, notification_prefix = _resolve_skip(
        metric,
        decision,
        delta_total,
        notifications_enabled,
        no_change_messages,
        notify_lineups,
        lineup_notification_delta_threshold,
        logger,
    )
    if skip:
        return

    metric_changes = _build_metric_changes(
        metric, changes_by_metric, baseline_players, new_players, optimal_lineups, player_deltas
    )

    _dispatch_metric_notifications(
        metric=metric,
        metric_changes=metric_changes,
        notify_lineups=notify_lineups,
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        flabs_status=flabs_status,
        now=now,
        bot=bot,
        send_notifications=send_notifications,
        logger=logger,
        notification_prefix=notification_prefix,
    )
    metric_state["last_notified_lineup"] = new_lineup
    metric_state["last_notified_projections"] = projection_snapshot
    metric_state["pending_bootstrap_notification"] = False


def _handle_topn_structure_notification(
    *,
    etr_topn_analysis: EtrTopNAnalysis | None,
    logger: logging.Logger,
    send_notifications: bool,
    bot: WebhookSender,
    topn_structure_notification_enabled: bool,
    topn_structure_notification_cooldown_minutes: int,
    topn_structure_exposure_move_threshold: float,
    topn_structure_stabilization_runs: int,
    topn_structure_movers_count: int,
    topn_structure_movers_hard_cap: int,
    topn_structure_tier_max_names: int,
) -> None:
    if etr_topn_analysis is None or not _is_valid_topn_analysis_payload(etr_topn_analysis):
        logger.warning("Top-N structure notification decision: action=suppress reasons=invalid_topn_analysis")
        return

    topn_state = topn_notification_state.load_notification_state()
    topn_decision = decide_topn_structure_notification(
        etr_topn_analysis,
        topn_state,
        now=datetime.now(timezone.utc),
        topn_structure_notification_enabled=topn_structure_notification_enabled,
        topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
        topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
        topn_structure_stabilization_runs=topn_structure_stabilization_runs,
        topn_structure_movers_count=topn_structure_movers_count,
        topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
        topn_structure_tier_max_names=topn_structure_tier_max_names,
    )
    _log_topn_structure_decision(
        logger,
        action=cast(str, topn_decision["action"]),
        reasons=topn_decision["reasons"],
    )
    if topn_decision["action"] == "send" and topn_decision["message"] is not None:
        logger.info(topn_decision["message"])
        if send_notifications:
            bot.send_message(topn_decision["message"])
            topn_notification_state.save_notification_state(topn_decision["next_state"])
        else:
            logger.info("Notifications disabled; would send Top-N structure update.")
    else:
        topn_notification_state.save_notification_state(topn_decision["next_state"])


def utc_now() -> datetime:
    """The production clock for lineup notifications."""
    return datetime.now(timezone.utc)


def handle_notifications_and_changes(
    optimal_lineups: OptimalLineups,
    bot: WebhookSender,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_data_available: bool,
    combined_dict: ProjectionTable,
    notify_lineups: NotifyLineups,
    send_notifications: bool = False,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
    flabs_status: str = "available",
    lineup_notification_delta_threshold: float = 0.0,
    *,
    state_store: NotificationStateStore,
    clock: Callable[[], datetime],
    etr_dict: ProjectionTable | None = None,
    flabs_dict: ProjectionTable | None = None,
    etr_topn_analysis: EtrTopNAnalysis | None = None,
    topn_structure_notification_enabled: bool = True,
    topn_structure_notification_cooldown_minutes: int = 15,
    topn_structure_exposure_move_threshold: float = 20.0,
    topn_structure_stabilization_runs: int = 2,
    topn_structure_movers_count: int = 5,
    topn_structure_movers_hard_cap: int = 7,
    topn_structure_tier_max_names: int = 8,
) -> None:
    """Decide, render, send and persist each Metric's lineup notification for this run.

    ``etr_dict``, ``flabs_dict`` and ``combined_dict`` are this run's ETR, FL and Averaged projection
    tables. Each Metric's Player deltas compare its table with the baseline snapshot saved at that
    Metric's last notification.

    ``state_store`` loads the notification state once and saves it after each Metric. ``bot`` sends
    the messages. ``clock`` gives the time the data-age line in messages is measured from. Metrics
    missing from ``optimal_lineups`` keep their stored state.
    """
    logger = logging.getLogger(__name__)
    if not optimal_lineups:
        logger.warning("No optimal lineups generated; skipping lineup processing.")
        return

    state = state_store.load()
    now = clock()
    snapshots = _projection_snapshots(etr_dict, flabs_dict, combined_dict)
    player_deltas_by_metric = _player_deltas_by_metric(optimal_lineups, state, snapshots)
    inject_deltas(optimal_lineups, player_deltas_by_metric)
    detected_changes = compare_lineups(_rendered_baseline_lineups(state), optimal_lineups)
    changes_by_metric: dict[str, LineupChange] = {change["metric"]: change for change in detected_changes}

    no_change_messages = _build_no_change_messages(etr_data_available, combined_dict)

    for metric, new_lineup in optimal_lineups.items():
        _process_metric(
            metric=metric,
            new_lineup=new_lineup,
            projection_snapshot=snapshots.get(metric, {}),
            player_deltas=player_deltas_by_metric[metric],
            state=state,
            changes_by_metric=changes_by_metric,
            optimal_lineups=optimal_lineups,
            notify_lineups=notify_lineups,
            required_players=required_players,
            ignored_players=ignored_players,
            constraint_conflicts=constraint_conflicts,
            etr_last_updated=etr_last_updated,
            flabs_last_updated=flabs_last_updated,
            flabs_status=flabs_status,
            now=now,
            bot=bot,
            send_notifications=send_notifications,
            lineup_notification_delta_threshold=lineup_notification_delta_threshold,
            no_change_messages=no_change_messages,
            logger=logger,
        )
        # Persist after each Metric so its baseline survives a later Metric's (or the
        # Top-N) send raising. A Metric whose own send raises is never saved.
        state_store.save(state)

    _handle_topn_structure_notification(
        etr_topn_analysis=etr_topn_analysis,
        logger=logger,
        send_notifications=send_notifications,
        bot=bot,
        topn_structure_notification_enabled=topn_structure_notification_enabled,
        topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
        topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
        topn_structure_stabilization_runs=topn_structure_stabilization_runs,
        topn_structure_movers_count=topn_structure_movers_count,
        topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
        topn_structure_tier_max_names=topn_structure_tier_max_names,
    )
