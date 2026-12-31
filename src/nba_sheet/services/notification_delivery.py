"""A Metric's lineup notification message: the Opto change it reports, its send, and its baseline."""

from __future__ import annotations

import logging

from dfs_common.discord import WebhookSender, WebhookSendError

from nba_sheet.services.discord_notification_builder import split_discord_notification
from nba_sheet.services.lineup_change_notifications import LineupNotification
from nba_sheet.services.lineup_notification_run import LineupNotificationRun, TopNUpdate
from nba_sheet.services.metrics import AVERAGED, ETR
from nba_sheet.services.opto_comparison import OptoComparison, same_players_and_salaries
from nba_sheet.services.player_deltas_service import compute_player_deltas
from nba_sheet.services.types import (
    LineupChange,
    LineupResult,
    MetricNotificationState,
    OptimalLineups,
    ProjectionSnapshot,
)

logger = logging.getLogger(__name__)


def rendered_baseline_lineup(metric_state: MetricNotificationState) -> LineupResult | None:
    """A Metric's baseline Opto for the rendered message: its Swaps, Moves and total change.

    That is its last notified Opto. Before its first notification there is none, so a bootstrap
    message compares against the previous run's Opto instead. An Opto with no players is no baseline.
    """
    baseline = metric_state["last_notified_lineup"] or metric_state["current_lineup"]
    return baseline if baseline and baseline.get("Lineup") else None


def lineup_change(metric: str, comparison: OptoComparison) -> LineupChange:
    """The Metric's change to render, from its new Opto compared with ``rendered_baseline_lineup``."""
    if comparison.has_swaps:
        logger.info("Lineup changed for '%s'.", metric)
        logger.debug("Added: %s", comparison.swaps_in)
        logger.debug("Removed: %s", comparison.swaps_out)
    return {"metric": metric, "comparison": comparison}


def _same_as_etr(optimal_lineups: OptimalLineups, new_lineup: LineupResult) -> bool:
    etr_players = optimal_lineups.get(ETR.key, {}).get("Lineup", [])
    new_players = new_lineup.get("Lineup", [])
    if not etr_players or not new_players:
        return False
    return same_players_and_salaries(etr_players, new_players)


def send_notification(
    run: LineupNotificationRun,
    change: LineupChange,
    new_lineup: LineupResult,
    metric_state: MetricNotificationState,
    projection_snapshot: ProjectionSnapshot,
    notification_prefix: str | None,
    topn: TopNUpdate | None,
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
        delivered = deliver(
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

    move_baseline(metric_state, new_lineup, projection_snapshot)
    return topn_delivered


def move_baseline(
    metric_state: MetricNotificationState, lineup: LineupResult, projection_snapshot: ProjectionSnapshot
) -> None:
    """The channel has seen ``lineup``: it is what the Metric's next notification compares with."""
    metric_state["last_notified_lineup"] = lineup
    metric_state["last_notified_projections"] = projection_snapshot
    metric_state["pending_bootstrap_notification"] = False
    metric_state["undelivered"] = False
    metric_state["undelivered_debug_note"] = None


def _deliver_with_topn(
    run: LineupNotificationRun, notification: LineupNotification, topn: TopNUpdate, *, notification_name: str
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
    lineup_delivered = deliver(
        run.bot, split_discord_notification(notification.text), notification_name=notification_name, logger=run.logger
    )
    topn_delivered = deliver(run.bot, [topn.message], notification_name="Top-N", logger=run.logger)
    return lineup_delivered, topn_delivered


def deliver(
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
