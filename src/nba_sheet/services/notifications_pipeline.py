from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, cast

from dfs_common.discord import WebhookSender, WebhookSendError

from nba_sheet.services import topn_structure_notification_state as topn_notification_state
from nba_sheet.services.discord_notification_builder import split_discord_notification
from nba_sheet.services.lineup_card import SHEET_URL
from nba_sheet.services.lineup_change_notifications import LineupNotification, render_lineup_notification
from nba_sheet.services.lineup_comparison_identity import lineups_effectively_same, lineups_have_same_players
from nba_sheet.services.lineup_handler import NotificationStateStore, compare_lineups, normalize_metric_state
from nba_sheet.services.metrics import AVERAGED, ETR, FL, METRICS, default_notify_lineups
from nba_sheet.services.player_deltas_service import build_projection_snapshot, compute_player_deltas
from nba_sheet.services.topn_structure_notifications import decide_topn_structure_notification
from nba_sheet.services.types import (
    EtrTopNAnalysis,
    LineupChange,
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


@dataclass(frozen=True)
class _MetricDecision:
    notify: bool
    reason: str
    set_pending_bootstrap: bool = False


_ZERO_DELTA_EPSILON = 1e-9


@dataclass(frozen=True)
class _TopNUpdate:
    """A Top-N update this run sends, decided before the Metrics send."""

    message: str
    container: dict


@dataclass(frozen=True)
class _Run:
    """This run's inputs that every Metric's lineup notification shares."""

    optimal_lineups: OptimalLineups
    notify_lineups: NotifyLineups
    send_notifications: bool
    threshold: float
    no_change_messages: dict[str, str]
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    etr_last_updated: datetime | None
    flabs_last_updated: datetime | None
    flabs_status: str
    now: datetime
    bot: WebhookSender
    logger: logging.Logger
    discord_components_v2: bool
    sheet_url: str

    def notifications_enabled(self, metric: str) -> bool:
        return bool(self.send_notifications and self.notify_lineups[metric])

    def render(self, change: LineupChange, debug_note: str | None) -> LineupNotification:
        return render_lineup_notification(
            change,
            required_players=self.required_players,
            ignored_players=self.ignored_players,
            constraint_conflicts=self.constraint_conflicts,
            etr_last_updated=self.etr_last_updated,
            flabs_last_updated=self.flabs_last_updated,
            flabs_status=self.flabs_status,
            now=self.now,
            sheet_url=self.sheet_url,
            debug_note=debug_note,
        )


def _should_notify_metric(
    *,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool = False,
) -> _MetricDecision:
    if not players_changed:
        if baseline_total is None and pending_bootstrap_notification and notifications_enabled:
            return _MetricDecision(notify=True, reason="bootstrap")
        return _MetricDecision(notify=False, reason="same_players")

    if baseline_total is None:
        if notifications_enabled:
            return _MetricDecision(notify=True, reason="bootstrap")
        return _MetricDecision(notify=False, reason="bootstrap_pending_disabled", set_pending_bootstrap=True)

    if not notifications_enabled:
        return _MetricDecision(notify=False, reason="notifications_disabled")

    if abs(new_total - baseline_total) > threshold:
        return _MetricDecision(notify=True, reason="threshold_exceeded")

    return _MetricDecision(notify=False, reason="under_threshold")


def _resend_undelivered_or_decide(
    *,
    undelivered: bool,
    players_changed: bool,
    baseline_total: float | None,
    new_total: float,
    threshold: float,
    notifications_enabled: bool,
    pending_bootstrap_notification: bool,
) -> _MetricDecision:
    """An undelivered notification is re-sent whatever the players and threshold say."""
    if undelivered and notifications_enabled:
        return _MetricDecision(notify=True, reason="undelivered")
    return _should_notify_metric(
        players_changed=players_changed,
        baseline_total=baseline_total,
        new_total=new_total,
        threshold=threshold,
        notifications_enabled=notifications_enabled,
        pending_bootstrap_notification=pending_bootstrap_notification,
    )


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


def _rendered_baseline_lineup(metric_state: MetricNotificationState) -> LineupResult | None:
    """A Metric's baseline Opto for the rendered total change and added/removed.

    That is its last notified Opto. Before its first notification there is none, so a bootstrap
    message compares against the previous run's Opto instead.
    """
    return metric_state["last_notified_lineup"] or metric_state["current_lineup"] or None


def _lineup_change(metric: str, baseline_lineup: LineupResult | None, new_lineup: LineupResult) -> LineupChange:
    """The players added and removed since the Metric's rendered baseline Opto."""
    detected = compare_lineups({metric: baseline_lineup} if baseline_lineup else {}, {metric: new_lineup})
    if detected:
        return detected[0]
    return {
        "metric": metric,
        "added": [],
        "removed": [],
        "new_lineup": new_lineup.get("Lineup", []),
        "old_lineup": (baseline_lineup or {}).get("Lineup", []),
    }


def _same_as_etr(optimal_lineups: OptimalLineups, new_lineup: LineupResult) -> bool:
    etr_players = optimal_lineups.get(ETR.key, {}).get("Lineup", [])
    new_players = new_lineup.get("Lineup", [])
    if not etr_players or not new_players:
        return False
    return lineups_effectively_same(etr_players, new_players)


def _decide_metric(
    run: _Run, metric: str, metric_state: MetricNotificationState, new_lineup: LineupResult
) -> tuple[_MetricDecision, float | None]:
    """Decide whether the Metric notifies; also returns the total change since its last notification."""
    old_players = metric_state["current_lineup"].get("Lineup", [])
    players_changed = not lineups_have_same_players(old_players, new_lineup.get("Lineup", []))
    baseline_lineup = metric_state["last_notified_lineup"]
    baseline_total = _metric_total(baseline_lineup, metric) if baseline_lineup else None
    new_total = _metric_total(new_lineup, metric)
    delta_total = (new_total - baseline_total) if baseline_total is not None else None
    decision = _resend_undelivered_or_decide(
        undelivered=metric_state["undelivered"],
        players_changed=players_changed,
        baseline_total=baseline_total,
        new_total=new_total,
        threshold=run.threshold,
        notifications_enabled=run.notifications_enabled(metric),
        pending_bootstrap_notification=metric_state["pending_bootstrap_notification"],
    )
    if players_changed and delta_total is not None:
        run.logger.info(
            "Lineup notification delta decision for %s: baseline=%.2f, new=%.2f, delta=%+.2f, "
            "threshold=%.2f, notify=%s, reason=%s.",
            metric,
            baseline_total,
            new_total,
            delta_total,
            run.threshold,
            decision.notify,
            decision.reason,
        )
    return decision, delta_total


def _debug_prefix(run: _Run, metric: str, decision: _MetricDecision, delta_total: float | None) -> str | None:
    """The prefix for a debug send of a nonzero change at or under the threshold, else ``None``."""
    if decision.reason != "under_threshold" or delta_total is None:
        return None
    if abs(delta_total) <= _ZERO_DELTA_EPSILON or not run.notifications_enabled(metric):
        return None
    run.logger.info(
        "Sending debug visibility lineup notification for %s: |delta|=%.2f <= threshold=%.2f.",
        metric,
        abs(delta_total),
        run.threshold,
    )
    return (
        "DEBUG: Sent despite delta threshold "
        f"(|delta|={abs(delta_total):.2f} <= threshold={run.threshold:.2f}); "
        "this would normally be suppressed."
    )


def _resolve_send(
    run: _Run, metric: str, decision: _MetricDecision, delta_total: float | None
) -> tuple[bool, str | None]:
    """Returns (send, notification_prefix)."""
    if decision.notify:
        if decision.reason == "threshold_exceeded" and delta_total is not None:
            run.logger.info(
                "Sending lineup notification for %s: |delta|=%.2f > threshold=%.2f.",
                metric,
                abs(delta_total),
                run.threshold,
            )
        return True, None

    prefix = _debug_prefix(run, metric, decision, delta_total)
    if prefix is not None:
        return True, prefix

    no_change_message = run.no_change_messages.get(metric)
    if no_change_message and run.notify_lineups[metric] and decision.reason == "same_players":
        run.logger.info(no_change_message)
    return False, None


def _process_metric(
    run: _Run,
    metric: str,
    new_lineup: LineupResult,
    metric_state: MetricNotificationState,
    projection_snapshot: ProjectionSnapshot,
    topn: _TopNUpdate | None,
) -> bool | None:
    """Returns whether ``topn``, sent in the same message, was delivered; ``None`` if it wasn't sent."""
    change = _lineup_change(metric, _rendered_baseline_lineup(metric_state), new_lineup)
    decision, delta_total = _decide_metric(run, metric, metric_state, new_lineup)
    _record_run(metric_state, new_lineup, decision)

    send, notification_prefix = _resolve_send(run, metric, decision, delta_total)
    if not send:
        return None
    if decision.reason == "undelivered":
        # A re-send goes out as the send that failed did: a DEBUG send keeps its DEBUG note.
        notification_prefix = metric_state["undelivered_debug_note"]
    return _send_notification(run, change, new_lineup, metric_state, projection_snapshot, notification_prefix, topn)


def _record_run(metric_state: MetricNotificationState, new_lineup: LineupResult, decision: _MetricDecision) -> None:
    """Every run moves the Metric's current Opto forward, sent or not.

    A pending bootstrap is cleared only once its message is delivered (``_send_notification``).
    """
    metric_state["current_lineup"] = new_lineup
    if decision.set_pending_bootstrap:
        metric_state["pending_bootstrap_notification"] = True


def _send_notification(
    run: _Run,
    change: LineupChange,
    new_lineup: LineupResult,
    metric_state: MetricNotificationState,
    projection_snapshot: ProjectionSnapshot,
    notification_prefix: str | None,
    topn: _TopNUpdate | None,
) -> bool | None:
    """Render and send the Metric's message, then move its notification baseline forward.

    A failed send is logged and leaves the baseline where it was, marking the Metric undelivered so
    the next run re-sends it. ``topn`` goes in the same message; the return says whether it was
    delivered, or is ``None`` when there was none.
    """
    # Player deltas are computed once, here, only for a Metric that sends.
    baseline = metric_state["last_notified_projections"]
    change["player_deltas"] = compute_player_deltas(projection_snapshot, baseline)
    change["no_baseline"] = baseline is None
    if change["metric"] == AVERAGED.key:
        change["same_as_etr"] = _same_as_etr(run.optimal_lineups, new_lineup)
    notification = run.render(change, notification_prefix)
    run.logger.info(notification.text)
    topn_delivered = None
    if topn is not None:
        delivered, topn_delivered = _deliver_with_topn(run, notification, topn, notification_name=change["metric"])
    else:
        components = [notification.container] if run.discord_components_v2 else None
        delivered = _deliver(
            run.bot,
            split_discord_notification(notification.text),
            components=components,
            notification_name=change["metric"],
            logger=run.logger,
        )
    if not delivered:
        metric_state["undelivered"] = True
        metric_state["undelivered_debug_note"] = notification_prefix
        return topn_delivered

    metric_state["last_notified_lineup"] = new_lineup
    metric_state["last_notified_projections"] = projection_snapshot
    metric_state["pending_bootstrap_notification"] = False
    metric_state["undelivered"] = False
    metric_state["undelivered_debug_note"] = None
    return topn_delivered


def _deliver_with_topn(
    run: _Run, notification: LineupNotification, topn: _TopNUpdate, *, notification_name: str
) -> tuple[bool, bool]:
    """Send the lineup card and the Top-N card as one message; returns (lineup delivered, Top-N delivered).

    A failed combined send is logged and each stage 1 text is re-sent on its own.
    """
    try:
        run.bot.send_components([notification.container, topn.container])
    except WebhookSendError as exc:
        run.logger.warning(
            "Components V2 send failed; falling back to text. notification=%s+Top-N error=%s", notification_name, exc
        )
    else:
        return True, True
    lineup_delivered = _deliver(
        run.bot, split_discord_notification(notification.text), notification_name=notification_name, logger=run.logger
    )
    topn_delivered = _deliver(run.bot, [topn.message], notification_name="Top-N", logger=run.logger)
    return lineup_delivered, topn_delivered


def _deliver(
    bot: WebhookSender,
    messages: list[str],
    *,
    components: list[dict] | None = None,
    notification_name: str,
    logger: logging.Logger,
) -> bool:
    """Send ``components`` as a Components V2 message, falling back to the prepared text messages.

    A failed V2 send is logged and re-sent as text. Any failed text send is logged as
    ``NOTIFICATION_FAILURE`` and returns False, including after a partially delivered sequence.
    """
    if components is not None:
        try:
            bot.send_components(components)
        except WebhookSendError as exc:
            logger.warning(
                "Components V2 send failed; falling back to text. notification=%s error=%s", notification_name, exc
            )
        else:
            return True
    return _deliver_text(bot, messages, notification_name=notification_name, logger=logger)


def _deliver_text(bot: WebhookSender, messages: list[str], *, notification_name: str, logger: logging.Logger) -> bool:
    try:
        for message in messages:
            bot.send_message(message)
    except WebhookSendError as exc:
        logger.error("NOTIFICATION_FAILURE notification=%s error=%s", notification_name, exc)
        return False
    return True


def _decide_topn_structure_notification(
    *,
    etr_topn_analysis: EtrTopNAnalysis | None,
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
    return topn_decision


def _topn_update(
    topn_decision: TopNStructureNotificationDecision | None, *, send_notifications: bool, discord_components_v2: bool
) -> _TopNUpdate | None:
    """The Top-N card that can share ETR's message this run, if Top-N sends as a card."""
    if topn_decision is None or topn_decision["action"] != "send" or not send_notifications:
        return None
    message, container = topn_decision["message"], topn_decision["container"]
    if message is None or container is None or not discord_components_v2:
        return None
    return _TopNUpdate(message=message, container=container)


def _handle_topn_structure_notification(
    topn_decision: TopNStructureNotificationDecision | None,
    *,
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
            _send_topn_and_save_state(bot, topn_decision["message"], components, topn_decision["next_state"], logger)
        else:
            logger.info("Notifications disabled; would send Top-N structure update.")
    else:
        topn_notification_state.save_notification_state(topn_decision["next_state"])


def _topn_components(container: dict | None, discord_components_v2: bool) -> list[dict] | None:
    return [container] if container and discord_components_v2 else None


def _send_topn_and_save_state(
    bot: WebhookSender,
    message: str,
    components: list[dict] | None,
    next_state: TopNStructureNotificationState,
    logger: logging.Logger,
) -> None:
    """A failed send leaves the saved Top-N state as it was, so the next run decides again."""
    if _deliver(bot, [message], components=components, notification_name="Top-N", logger=logger):
        topn_notification_state.save_notification_state(next_state)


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

    ``state_store`` loads the notification state once and saves it after each Metric. ``bot`` sends
    the messages. ``clock`` gives the time the data-age line in messages is measured from. Metrics
    missing from ``optimal_lineups`` keep their stored state.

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
    run = _Run(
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
    topn_sent_with_etr = _process_metrics(run, state, state_store, snapshots, topn, topn_decision)
    if not topn_sent_with_etr:
        _handle_topn_structure_notification(
            topn_decision,
            logger=logger,
            send_notifications=send_notifications,
            bot=bot,
            discord_components_v2=discord_components_v2,
        )


def _process_metrics(
    run: _Run,
    state: NotificationStateByMetric,
    state_store: NotificationStateStore,
    snapshots: dict[str, ProjectionSnapshot],
    topn: _TopNUpdate | None,
    topn_decision: TopNStructureNotificationDecision | None,
) -> bool:
    """Process and save each Metric in turn; returns whether ETR's message carried ``topn``."""
    topn_sent_with_etr = False
    for metric, new_lineup in run.optimal_lineups.items():
        metric_state = state[metric] = normalize_metric_state(state.get(metric))
        carried = topn if metric == ETR.key else None
        topn_delivered = _process_metric(run, metric, new_lineup, metric_state, snapshots.get(metric, {}), carried)
        # Persist before Top-N, so its save failure cannot lose an already-delivered Metric's baseline.
        state_store.save(state)
        if topn_delivered is not None:
            topn_sent_with_etr = True
            _save_delivered_topn_state(topn_decision, topn_delivered)
    return topn_sent_with_etr


def _save_delivered_topn_state(topn_decision: TopNStructureNotificationDecision | None, delivered: bool) -> None:
    """Top-N's state moves on only once its update is delivered."""
    if delivered and topn_decision is not None:
        topn_notification_state.save_notification_state(topn_decision["next_state"])
