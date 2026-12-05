from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Callable, cast

from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_notification_state
from nba_sheet.services.lineup_card import SHEET_URL
from nba_sheet.services.lineup_handler import NotificationStateStore, normalize_metric_state
from nba_sheet.services.lineup_notification_run import LineupNotificationRun, TopNUpdate
from nba_sheet.services.metrics import AVERAGED, ETR, FL, METRICS, default_notify_lineups
from nba_sheet.services.notification_delivery import (
    deliver,
    lineup_change,
    rendered_baseline_lineup,
    send_notification,
)
from nba_sheet.services.notification_metric_decisions import decide_metric, record_run, resolve_send
from nba_sheet.services.player_deltas_service import build_projection_snapshot
from nba_sheet.services.topn_structure_notification_state import TopNNotificationStateStore
from nba_sheet.services.topn_structure_notifications import decide_topn_structure_notification
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    LineupResult,
    MetricNotificationState,
    NotificationStateByMetric,
    NotifyLineups,
    OptimalLineups,
    ProjectionSnapshot,
    ProjectionTable,
    TopNStructureNotificationDecision,
    TopNStructureNotificationState,
)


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


def _build_no_change_messages(etr_data_available: bool, combined_dict: ProjectionTable) -> dict[str, str]:
    no_change_messages: dict[str, str] = {}
    if etr_data_available:
        no_change_messages[ETR.key] = f"No changes detected in the optimized lineups for {ETR.key}."
    if combined_dict:
        no_change_messages[AVERAGED.key] = f"No changes detected in the optimized lineups for {AVERAGED.key}."
    return no_change_messages


def _projection_snapshots(
    etr_dict: ProjectionTable, flabs_dict: ProjectionTable, combined_dict: ProjectionTable
) -> dict[str, ProjectionSnapshot]:
    """Snapshot each Metric's full projection table using that Metric's Projection field."""
    tables = {ETR.key: etr_dict, FL.key: flabs_dict, AVERAGED.key: combined_dict}
    return {metric.key: build_projection_snapshot(tables[metric.key], metric.projection_field) for metric in METRICS}


def _process_metric(
    run: LineupNotificationRun,
    metric: str,
    new_lineup: LineupResult,
    metric_state: MetricNotificationState,
    projection_snapshot: ProjectionSnapshot,
    topn: TopNUpdate | None,
) -> bool | None:
    """Returns whether ``topn``, sent in the same message, was delivered; ``None`` if it wasn't sent."""
    change = lineup_change(metric, rendered_baseline_lineup(metric_state), new_lineup)
    decision, delta_total = decide_metric(run, metric, metric_state, new_lineup)
    record_run(metric_state, new_lineup, decision)

    send, notification_prefix = resolve_send(run, metric, decision, delta_total)
    if not send:
        return None
    if decision.reason == "undelivered":
        # A re-send goes out as the send that failed did: a DEBUG send keeps its DEBUG note.
        notification_prefix = metric_state["undelivered_debug_note"]
    return send_notification(run, change, new_lineup, metric_state, projection_snapshot, notification_prefix, topn)


def _decide_topn_structure_notification(
    *,
    etr_topn_analysis: EtrTopNAnalysis | None,
    topn_state_store: TopNNotificationStateStore,
    now: datetime,
    logger: logging.Logger,
    topn_structure_notification_enabled: bool,
    topn_structure_notification_cooldown_minutes: int,
    topn_structure_exposure_move_threshold: float,
    topn_structure_stabilization_runs: int,
    topn_structure_movers_count: int,
    topn_structure_movers_hard_cap: int,
    topn_structure_tier_max_names: int,
) -> TopNStructureNotificationDecision | None:
    """This run's Top-N decision, or ``None`` for a missing or invalid analysis."""
    if etr_topn_analysis is None or not _is_valid_topn_analysis_payload(etr_topn_analysis):
        logger.warning("Top-N structure notification decision: action=suppress reasons=invalid_topn_analysis")
        return None

    topn_decision = decide_topn_structure_notification(
        etr_topn_analysis,
        topn_state_store.load(),
        now=now,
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
    return topn_decision


def _topn_update(
    topn_decision: TopNStructureNotificationDecision | None, *, send_notifications: bool, discord_components_v2: bool
) -> TopNUpdate | None:
    """The Top-N card that can share ETR's message this run, if Top-N sends as a card."""
    if topn_decision is None or topn_decision["action"] != "send" or not send_notifications:
        return None
    message, container = topn_decision["message"], topn_decision["container"]
    if message is None or container is None or not discord_components_v2:
        return None
    return TopNUpdate(message=message, container=container)


def _handle_topn_structure_notification(
    topn_decision: TopNStructureNotificationDecision | None,
    *,
    topn_state_store: TopNNotificationStateStore,
    logger: logging.Logger,
    send_notifications: bool,
    bot: WebhookSender,
    discord_components_v2: bool,
) -> None:
    """Send Top-N alone, or save its state when it doesn't send."""
    if topn_decision is None:
        return
    if topn_decision["action"] == "send" and topn_decision["message"] is not None:
        if send_notifications:
            components = _topn_components(topn_decision["container"], discord_components_v2)
            _send_topn_and_save_state(
                bot, topn_decision["message"], components, topn_decision["next_state"], topn_state_store, logger
            )
        else:
            logger.info("Notifications disabled; would send Top-N structure update.")
    else:
        topn_state_store.save(topn_decision["next_state"])


def _topn_components(container: dict | None, discord_components_v2: bool) -> list[dict] | None:
    return [container] if container and discord_components_v2 else None


def _send_topn_and_save_state(
    bot: WebhookSender,
    message: str,
    components: list[dict] | None,
    next_state: TopNStructureNotificationState,
    topn_state_store: TopNNotificationStateStore,
    logger: logging.Logger,
) -> None:
    """A failed send leaves the saved Top-N state as it was, so the next run decides again."""
    if deliver(bot, [message], components=components, notification_name="Top-N", logger=logger):
        topn_state_store.save(next_state)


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
    topn_state_store: TopNNotificationStateStore,
    clock: Callable[[], datetime],
    etr_dict: ProjectionTable,
    flabs_dict: ProjectionTable,
    combined_all_dict: ProjectionTable,
    etr_topn_analysis: EtrTopNAnalysis | None = None,
    topn_structure_notification_enabled: bool = True,
    topn_structure_notification_cooldown_minutes: int = 15,
    topn_structure_exposure_move_threshold: float = 20.0,
    topn_structure_stabilization_runs: int = 2,
    topn_structure_movers_count: int = 5,
    topn_structure_movers_hard_cap: int = 7,
    topn_structure_tier_max_names: int = 8,
    discord_components_v2: bool = False,
    spreadsheet_id: str = "",
) -> None:
    """Decide, render, send and persist each Metric's lineup notification for this run.

    ``etr_dict``, ``flabs_dict`` and ``combined_all_dict`` are this run's full ETR, FL and Averaged
    projection tables, players with a zero projection included. Each Metric's Player deltas compare
    its table with the baseline snapshot saved at that Metric's last notification. ``combined_dict``
    is the scored Averaged table.

    ``state_store`` loads the notification state once and saves it after each Metric. ``topn_state_store``
    holds Top-N state, saved only once its update is delivered or when it doesn't send. ``bot`` sends
    the messages. ``clock`` gives this run's time: the data-age line in messages is measured from it,
    and Top-N cooldown and stabilization are judged by it. Metrics missing from ``optimal_lineups``
    keep their stored state.

    With ``discord_components_v2`` each lineup notification is sent as a card whose button opens the
    Sheet ``spreadsheet_id`` (no button when it is empty), falling back to its stage 1 text; without it,
    only the text is sent.
    When ETR's notification and a Top-N card both send, they go as one message, ETR's card first.
    """
    logger = logging.getLogger(__name__)
    if not optimal_lineups:
        logger.warning("No optimal lineups generated; skipping lineup processing.")
        return

    state = state_store.load()
    snapshots = _projection_snapshots(etr_dict, flabs_dict, combined_all_dict)
    run = LineupNotificationRun(
        optimal_lineups=optimal_lineups,
        notify_lineups={**default_notify_lineups(), **notify_lineups},
        send_notifications=send_notifications,
        threshold=lineup_notification_delta_threshold,
        no_change_messages=_build_no_change_messages(etr_data_available, combined_dict),
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        flabs_status=flabs_status,
        now=clock(),
        bot=bot,
        logger=logger,
        discord_components_v2=discord_components_v2,
        sheet_url=SHEET_URL.format(spreadsheet_id=spreadsheet_id) if spreadsheet_id else "",
    )

    # Top-N is decided first, so ETR's lineup notification can carry it in the same message.
    topn_decision = _decide_topn_structure_notification(
        etr_topn_analysis=etr_topn_analysis,
        topn_state_store=topn_state_store,
        now=run.now,
        logger=logger,
        topn_structure_notification_enabled=topn_structure_notification_enabled,
        topn_structure_notification_cooldown_minutes=topn_structure_notification_cooldown_minutes,
        topn_structure_exposure_move_threshold=topn_structure_exposure_move_threshold,
        topn_structure_stabilization_runs=topn_structure_stabilization_runs,
        topn_structure_movers_count=topn_structure_movers_count,
        topn_structure_movers_hard_cap=topn_structure_movers_hard_cap,
        topn_structure_tier_max_names=topn_structure_tier_max_names,
    )
    topn = _topn_update(
        topn_decision, send_notifications=send_notifications, discord_components_v2=discord_components_v2
    )
    topn_sent_with_etr = _process_metrics(run, state, state_store, topn_state_store, snapshots, topn, topn_decision)
    if not topn_sent_with_etr:
        _handle_topn_structure_notification(
            topn_decision,
            topn_state_store=topn_state_store,
            logger=logger,
            send_notifications=send_notifications,
            bot=bot,
            discord_components_v2=discord_components_v2,
        )


def _process_metrics(
    run: LineupNotificationRun,
    state: NotificationStateByMetric,
    state_store: NotificationStateStore,
    topn_state_store: TopNNotificationStateStore,
    snapshots: dict[str, ProjectionSnapshot],
    topn: TopNUpdate | None,
    topn_decision: TopNStructureNotificationDecision | None,
) -> bool:
    """Process and save each Metric in turn; returns whether ETR's message carried ``topn``."""
    topn_sent_with_etr = False
    for metric, new_lineup in run.optimal_lineups.items():
        metric_state = state[metric] = normalize_metric_state(state.get(metric))
        carried = topn if metric == ETR.key else None
        topn_delivered = _process_metric(run, metric, new_lineup, metric_state, snapshots.get(metric, {}), carried)
        state_store.save(state)
        if topn_delivered is not None:
            topn_sent_with_etr = True
            _save_delivered_topn_state(topn_state_store, topn_decision, topn_delivered)
    return topn_sent_with_etr


def _save_delivered_topn_state(
    topn_state_store: TopNNotificationStateStore,
    topn_decision: TopNStructureNotificationDecision | None,
    delivered: bool,
) -> None:
    """Top-N's state moves on only once its update is delivered."""
    if delivered and topn_decision is not None:
        topn_state_store.save(topn_decision["next_state"])
