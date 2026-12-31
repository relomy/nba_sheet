from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from functools import partial

from dfs_common.discord import WebhookSender

from nba_sheet.services import topn_structure_notification_state as topn_notification_state
from nba_sheet.services.lineup_check import LineupCheck
from nba_sheet.services.lineup_handler import NotificationStateStore, normalize_metric_state
from nba_sheet.services.lineup_notification_run import LineupNotificationRun, TopNUpdate
from nba_sheet.services.metrics import AVERAGED, ETR, FL, METRICS, default_notify_lineups
from nba_sheet.services.notification_delivery import (
    deliver,
    lineup_change,
    rendered_baseline_lineup,
    send_notification,
)
from nba_sheet.services.notification_metric_decisions import (
    decide_metric,
    notified_baseline_lineup,
    record_run,
    resolve_send,
)
from nba_sheet.services.notification_settings import NotificationSettings, TopNNotificationSettings
from nba_sheet.services.opto_comparison import compare_optos
from nba_sheet.services.player_deltas_service import build_projection_snapshot
from nba_sheet.services.topn_structure_notification_state import TopNNotificationStateStore
from nba_sheet.services.topn_structure_notifications import decide_topn_structure_notification
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    LineupResult,
    MetricNotificationState,
    NotificationStateByMetric,
    OptimalLineups,
    ProjectionSnapshot,
    ProjectionTable,
    TopNStructureNotificationAction,
    TopNStructureNotificationDecision,
    TopNStructureNotificationState,
    TopNStructureReason,
)


def _log_topn_structure_decision(
    logger: logging.Logger, *, action: TopNStructureNotificationAction, reasons: list[TopNStructureReason]
) -> None:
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
    return not min_lineup_diff < 0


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
    check: Callable[..., bool] | None,
) -> bool | None:
    """Returns whether ``topn``, sent in the same message, was delivered; ``None`` if it wasn't sent.

    ``check`` is the Lineup check's ``check_new_lineup``, for ETR only.
    """
    # The rendered message and the send decision each compare the new Opto with their own baseline Opto.
    previous, baseline = metric_state["current_lineup"], rendered_baseline_lineup(metric_state)
    change = lineup_change(metric, compare_optos(metric, baseline, new_lineup))
    since_notified = compare_optos(metric, notified_baseline_lineup(metric_state), new_lineup)
    decision, delta_total = decide_metric(run, metric, metric_state, since_notified)
    record_run(metric_state, new_lineup, decision)
    if check and check(metric_state, previous=previous, projections=projection_snapshot):
        run.logger.info("The Lineup check takes the place of this run's %s lineup notification.", metric)
        return None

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
    settings: TopNNotificationSettings,
) -> TopNStructureNotificationDecision | None:
    """This run's Top-N decision, or ``None`` for a missing or invalid analysis."""
    if etr_topn_analysis is None or not _is_valid_topn_analysis_payload(etr_topn_analysis):
        logger.warning("Top-N structure notification decision: action=suppress reasons=invalid_topn_analysis")
        return None

    topn_decision = decide_topn_structure_notification(
        etr_topn_analysis, topn_state_store.load(), now=now, settings=settings
    )
    _log_topn_structure_decision(
        logger,
        action=topn_decision["action"],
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


def handle_notifications_and_changes(
    optimal_lineups: OptimalLineups,
    bot: WebhookSender,
    required_players: list[str],
    ignored_players: list[str],
    constraint_conflicts: list[str],
    etr_data_available: bool,
    combined_dict: ProjectionTable,
    etr_last_updated: datetime | None = None,
    flabs_last_updated: datetime | None = None,
    flabs_status: str = "available",
    *,
    settings: NotificationSettings,
    state_store: NotificationStateStore,
    topn_state_store: TopNNotificationStateStore,
    now: datetime,
    etr_dict: ProjectionTable,
    flabs_dict: ProjectionTable,
    combined_all_dict: ProjectionTable,
    etr_topn_analysis: EtrTopNAnalysis | None = None,
    lineup_check: LineupCheck | None = None,
) -> None:
    """Decide, render, send and persist each Metric's lineup notification for this run.

    ``etr_dict``, ``flabs_dict`` and ``combined_all_dict`` are this run's full ETR, FL and Averaged
    projection tables, players with a zero projection included. Each Metric's Player deltas compare
    its table with the baseline snapshot saved at that Metric's last notification. ``combined_dict``
    is the scored Averaged table.

    ``settings`` are the config settings, resolved once in ``config.py``. ``state_store`` loads the
    notification state once and saves it after each Metric. ``topn_state_store`` holds Top-N state,
    saved only once its update is delivered or when it doesn't send. ``bot`` sends the messages.
    ``now`` is this run's time: the data-age line in messages is measured from it, and Top-N
    cooldown and stabilization are judged by it. Metrics missing from ``optimal_lineups`` keep their
    stored state.

    With ``settings.discord_components_v2`` each lineup notification is sent as a card whose button
    opens ``settings.dashboard_url`` (no button when it is empty), falling back to its stage 1 text;
    without it, only the text is sent.
    When ETR's notification and a Top-N card both send, they go as one message, ETR's card first.

    ``lineup_check`` gets ETR's new lineup before its notification sends, which it replaces when the
    check reports Swaps. With no ETR data this run it works from the saved lineup.
    """
    logger = logging.getLogger(__name__)
    if not optimal_lineups:
        logger.warning("No optimal lineups generated; skipping lineup processing.")
        _check_without_etr(lineup_check, optimal_lineups, state_store, etr_data_available)
        return

    state = state_store.load()
    snapshots = _projection_snapshots(etr_dict, flabs_dict, combined_all_dict)
    run = LineupNotificationRun(
        optimal_lineups=optimal_lineups,
        notify_lineups={**default_notify_lineups(), **settings.notify_lineups},
        send_notifications=settings.send_notifications,
        threshold=settings.lineup_notification_delta_threshold,
        no_change_messages=_build_no_change_messages(etr_data_available, combined_dict),
        required_players=required_players,
        ignored_players=ignored_players,
        constraint_conflicts=constraint_conflicts,
        etr_last_updated=etr_last_updated,
        flabs_last_updated=flabs_last_updated,
        flabs_status=flabs_status,
        now=now,
        bot=bot,
        logger=logger,
        discord_components_v2=settings.discord_components_v2,
        dashboard_url=settings.dashboard_url,
    )

    # Top-N is decided first, so ETR's lineup notification can carry it in the same message.
    topn_decision = _decide_topn_structure_notification(
        etr_topn_analysis=etr_topn_analysis,
        topn_state_store=topn_state_store,
        now=run.now,
        logger=logger,
        settings=settings.topn,
    )
    topn = _topn_update(
        topn_decision,
        send_notifications=settings.send_notifications,
        discord_components_v2=settings.discord_components_v2,
    )
    topn_sent_with_etr = _process_metrics(
        run, state, state_store, topn_state_store, snapshots, topn, topn_decision, _etr_check(lineup_check, etr_dict)
    )
    _check_without_etr(lineup_check, optimal_lineups, state_store, etr_data_available)
    if not topn_sent_with_etr:
        _handle_topn_structure_notification(
            topn_decision,
            topn_state_store=topn_state_store,
            logger=logger,
            send_notifications=settings.send_notifications,
            bot=bot,
            discord_components_v2=settings.discord_components_v2,
        )


def _etr_check(lineup_check: LineupCheck | None, etr_table: ProjectionTable) -> Callable[..., bool] | None:
    return partial(lineup_check.check_new_lineup, etr_table=etr_table) if lineup_check else None


def _check_without_etr(
    lineup_check: LineupCheck | None,
    optimal_lineups: OptimalLineups,
    state_store: NotificationStateStore,
    etr_data_available: bool,
) -> None:
    """With no new ETR lineup this run, the Lineup check works from the saved one.

    Unless there were ETR projections to solve: then the saved lineup is not their answer, and goes unchecked.
    """
    if not lineup_check or ETR.key in optimal_lineups:
        return
    act = lineup_check.set_aside_saved if etr_data_available else lineup_check.check_saved
    act(state_store)


def _process_metrics(
    run: LineupNotificationRun,
    state: NotificationStateByMetric,
    state_store: NotificationStateStore,
    topn_state_store: TopNNotificationStateStore,
    snapshots: dict[str, ProjectionSnapshot],
    topn: TopNUpdate | None,
    topn_decision: TopNStructureNotificationDecision | None,
    check: Callable[..., bool] | None,
) -> bool:
    """Process and save each Metric in turn; returns whether ETR's message carried ``topn``."""
    topn_sent_with_etr = False
    for metric, new_lineup in run.optimal_lineups.items():
        metric_state = state[metric] = normalize_metric_state(state.get(metric))
        carried, metric_check = (topn, check) if metric == ETR.key else (None, None)
        topn_delivered = _process_metric(
            run, metric, new_lineup, metric_state, snapshots.get(metric, {}), carried, metric_check
        )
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
