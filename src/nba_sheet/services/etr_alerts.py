"""Discord alerts on the lineup webhook when ETR is unavailable near the slate; deduped by markers in the cooldown."""

from __future__ import annotations

import logging
from datetime import UTC

from dfs_common.discord import WebhookSender

from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, AlertView, EtrCooldown
from nba_sheet.services.notification_delivery import deliver
from nba_sheet.services.slate_window import in_slate_window

_ALERT_ERRORS = (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError)
RECOVERED = "ETR has recovered: usable projections were fetched."


def _next_attempt(view: AlertView) -> str:
    decision = view.next_attempt
    if decision.allowed:
        return "on the next run"
    if decision.until is None:
        return "none today"
    return decision.until.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _failing(view: AlertView) -> str:
    category = view.state.last_category or "unknown"
    label = "blocked" if category == ACCOUNT_BLOCKED else "failing"
    return f"ETR is {label}: {category}. Projections are stale. Next ETR attempt: {_next_attempt(view)}."


def _stale(view: AlertView) -> str:
    category = view.state.last_category or "unknown"
    return (
        f"ETR is stale going into lock: the pre-tip attempt failed ({category}). "
        f"Next ETR attempt: {_next_attempt(view)}."
    )


def _due(view: AlertView, pre_tip_failed: bool) -> tuple[str, dict] | None:
    """The one alert due now as (text, marker changes), or None. Sends only inside the slate window."""
    state, window = view.state, view.window
    if state.failure_count == 0:
        if not state.alerted:
            return None
        # A recovery outside the window clears the marker without a message.
        text = RECOVERED if in_slate_window(window, view.now) else ""
        return text, {"alerted": False, "stale_alerted_slate": None, "failing_alerted_slate": None}
    if window is None or not in_slate_window(window, view.now):
        return None
    if pre_tip_failed and state.stale_alerted_slate != window.slate_key:
        return _stale(view), {
            "alerted": True,
            "stale_alerted_slate": window.slate_key,
            "failing_alerted_slate": window.slate_key,
        }
    if state.failing_alerted_slate != window.slate_key:
        return _failing(view), {"alerted": True, "failing_alerted_slate": window.slate_key}
    return None


def _send(cooldown: EtrCooldown, bot: WebhookSender, logger: logging.Logger) -> None:
    view = cooldown.alert_view()
    due = _due(view, cooldown.pre_tip_attempt_failed())
    if due is None:
        return
    text, changes = due
    # The marker is saved first, so an alert never repeats because a write failed after the send;
    # a failed send then puts the old marker back so the next run inside the window retries.
    previous = {name: getattr(view.state, name) for name in changes}
    if not cooldown.record_alert(**changes):
        logger.warning("ETR alert marker could not be saved; the alert is not sent.")
        return
    if (
        text
        and not deliver(bot, [text], notification_name="ETR alert", logger=logger)
        and not cooldown.record_alert(**previous)
    ):
        logger.warning("ETR alert marker could not be restored; the alert will not be retried.")


def send_etr_alerts(cooldown: EtrCooldown, bot: WebhookSender, logger: logging.Logger) -> None:
    """Send the alert due now, if any. Never raises: an alert problem must not change the run or ETR behaviour."""
    try:
        _send(cooldown, bot, logger)
    except _ALERT_ERRORS as exc:  # the class only: some exception texts embed the webhook URL
        logger.warning("ETR alert skipped after %s.", type(exc).__name__)
