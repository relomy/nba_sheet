"""Discord alerts on the lineup webhook when ETR is unavailable near the slate; deduped by markers in the cooldown."""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from dfs_common.discord import WebhookSender

from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, LOGIN_FAILED, AlertView, EtrCooldown
from nba_sheet.services.implementations.etr.classifier import EtrPageCategory
from nba_sheet.services.notification_delivery import deliver
from nba_sheet.services.slate_window import in_slate_window

_EASTERN = ZoneInfo("America/New_York")
_REASONS = {
    ACCOUNT_BLOCKED: "ETR blocked the account for unusually high activity",
    EtrPageCategory.RATE_LIMITED: "ETR rate limited the request (HTTP 429)",
    EtrPageCategory.RESPONSE_UNINSPECTABLE: "The browser could not inspect an ETR response for an account block",
    EtrPageCategory.LOCKED_OUT: "ETR temporarily locked the account out",
    EtrPageCategory.SIGN_IN_CAPPED: "the daily ETR sign-in limit is reached",
    "cloudflare_challenge": "Cloudflare challenged the request",
    "sign_in_required": "ETR sign-in is required",
    "unusable_projections": "ETR returned no usable projections",
    LOGIN_FAILED: "ETR login failed",
}
RECOVERED = "ETR has recovered: usable projections were fetched."


def format_et(moment: datetime) -> str:
    """A time of day in US Eastern, like `5:40 PM ET`."""
    local = moment.astimezone(_EASTERN)
    return f"{local.hour % 12 or 12}:{local:%M %p} ET"


def failure_reason(category: str | None) -> str:
    """Plain wording for a failure category; the raw label of an unknown one is never shown."""
    return _REASONS.get(category or "") or "ETR failed with an unexpected error"


def _next_attempt(view: AlertView) -> str:
    decision = view.next_attempt
    if decision.allowed:
        return "on the next run"
    if decision.until is None:
        return "none today"
    return format_et(decision.until)


def _failing(view: AlertView) -> str:
    category = view.state.last_category
    label = "blocked" if category == ACCOUNT_BLOCKED else "failing"
    return (
        f"ETR is {label}: {failure_reason(category)}. Projections are stale. Next ETR attempt: {_next_attempt(view)}."
    )


def _stale(view: AlertView) -> str:
    return (
        f"ETR is stale going into lock: the pre-tip attempt failed ({failure_reason(view.state.last_category)}). "
        f"Next ETR attempt: {_next_attempt(view)}."
    )


def _recovered(view: AlertView) -> tuple[str, dict] | None:
    if not view.state.alerted:
        return None
    # A recovery outside the window clears the marker without a message.
    text = RECOVERED if in_slate_window(view.window, view.now) else ""
    return text, {"alerted": False, "stale_alerted_slate": None, "failing_alerted_slate": None}


def _due(view: AlertView, pre_tip_failed: bool) -> tuple[str, dict] | None:
    """The one alert due now as (text, marker changes), or None. Sends only inside the slate window.

    A recovery is a zero failure count or a browser delivery as the last outcome (the cooldown stays).
    """
    state, window = view.state, view.window
    if state.failure_count == 0 or state.browser_delivered:
        return _recovered(view)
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
    except Exception as exc:  # noqa: BLE001 - never raises; log the class only, as texts can embed the webhook URL
        logger.warning("ETR alert skipped after %s.", type(exc).__name__)
