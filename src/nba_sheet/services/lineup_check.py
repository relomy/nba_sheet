"""The Lineup check: one message per slate, shortly before its first game, on the ETR lineup.

A run with a new ETR lineup hands it to ``check_new_lineup``; any other run calls ``check_saved``.
Neither contacts ETR. What the check needs from one run to the next is in the ETR notification state.
The messages and the timing are described in ``docs/lineup-check.md``.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from dfs_common.discord import WebhookSender

from nba_sheet.clock import Now
from nba_sheet.services.discord_notification_builder import split_discord_notification
from nba_sheet.services.etr_outcome import LastEtrCheck
from nba_sheet.services.lineup_check_message import (
    LineupCheckMessage,
    out_of_date_message,
    swaps_message,
    unchanged_message,
)
from nba_sheet.services.lineup_handler import NotificationStateStore
from nba_sheet.services.lineup_notification_rendering import display_names
from nba_sheet.services.metrics import ETR, default_notify_lineups
from nba_sheet.services.notification_delivery import deliver, move_baseline
from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.opto_comparison import compare_optos, opto_total, same_player_names
from nba_sheet.services.slate_window import ScheduleUnavailable, SlateWindow, in_pre_tip_window
from nba_sheet.services.types import (
    LineupCheckState,
    LineupResult,
    MetricNotificationState,
    ProjectionSnapshot,
    ProjectionTable,
)

STALE_AFTER = timedelta(minutes=60)
"""With no successful ETR check for this long, the check warns instead of vouching for the lineup."""
_EASTERN = ZoneInfo("America/New_York")

logger = logging.getLogger(__name__)

DayTipoffs = Callable[[datetime], Mapping[str, datetime]]
"""Each team's tip-off on the Eastern date of the given moment; empty on a day with no games."""


def no_day_tipoffs(_now: datetime) -> Mapping[str, datetime]:
    return {}


def _moment(text: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(text or "")
    except ValueError:
        return None
    return parsed if parsed.tzinfo else None


def _eastern_date(moment: datetime) -> date:
    return moment.astimezone(_EASTERN).date()


def _from_today(text: str | None, now: datetime) -> datetime | None:
    """The saved time, only if it is from the Eastern date of ``now``."""
    moment = _moment(text)
    return moment if moment and _eastern_date(moment) == _eastern_date(now) else None


def _next_record(
    record: LineupCheckState | None,
    now: datetime,
    *,
    changed: bool,
    etr_table: ProjectionTable,
    projections_at: datetime | None,
) -> LineupCheckState:
    """What the run at ``now`` leaves for later runs; unsent swaps do not outlive their day."""
    return {
        "recorded_at": now.isoformat(),
        "players_changed_at": now.isoformat() if changed else record and record["players_changed_at"],
        "teams": sorted({str(player.get("Team") or "").upper() for player in etr_table.values()} - {""}),
        "projections_at": projections_at.isoformat() if projections_at else None,
        "unsent_swaps": record["unsent_swaps"] if record and _from_today(record["recorded_at"], now) else None,
        "sent_slate": record and record["sent_slate"],
    }


@dataclass(frozen=True)
class LineupCheck:
    """One run's Lineup check.

    ``clock`` is read when the check is decided, which can be minutes after the run started.
    ``etr_check`` is the latest ETR check, ``projections_at`` ETR's update time for this run's
    projections (``None`` if unknown), and ``stale_alerted`` says whether the ETR alerts already told
    the channel that a slate is stale going into lock.
    """

    settings: NotificationSettings
    bot: WebhookSender
    clock: Now
    day_tipoffs: DayTipoffs
    etr_check: LastEtrCheck | None
    projections_at: datetime | None
    stale_alerted: Callable[[str], bool]

    def check_new_lineup(
        self,
        metric_state: MetricNotificationState,
        *,
        previous: LineupResult,
        baseline: LineupResult | None,
        etr_table: ProjectionTable,
        projections: ProjectionSnapshot,
    ) -> bool:
        """Record this run's ETR lineup and send the check if it is due.

        ``metric_state`` already holds the new lineup, ``previous`` is the lineup before it and
        ``baseline`` the lineup the ETR alert would compare with. True when the check takes the place
        of this run's ETR alert.
        """
        now = self.clock()
        record = metric_state.get("lineup_check")
        changed = not same_player_names(previous.get("Lineup", []), metric_state["current_lineup"].get("Lineup", []))
        first_of_day = record is None or _from_today(record["recorded_at"], now) is None
        metric_state["lineup_check"] = _next_record(
            record, now, changed=changed, etr_table=etr_table, projections_at=self.projections_at
        )
        if changed and first_of_day:
            return False  # the day's first lineup: nobody has an earlier one to check, so the alert announces it
        return self._check(metric_state, baseline if changed else None, projections)

    def check_saved(self, state_store: NotificationStateStore) -> None:
        """Send the check from the saved lineup, for a run that computed no ETR lineup."""
        state = state_store.load()
        metric_state = state.get(ETR.key)
        if metric_state is None or metric_state.get("lineup_check") is None:
            return
        before = copy.deepcopy(metric_state)
        self._check(metric_state, None, None)
        if metric_state != before:
            state_store.save(state)

    def _enabled(self) -> bool:
        notify = {**default_notify_lineups(), **self.settings.notify_lineups}
        return bool(
            self.settings.send_notifications and notify[ETR.key] and self.settings.lineup_check_notification_enabled
        )

    def _due_slate(self, metric_state: MetricNotificationState, now: datetime) -> SlateWindow | None:
        """The slate to check now: 15 minutes before its first game, with today's lineup not yet checked."""
        record = metric_state.get("lineup_check")
        if record is None or not metric_state["current_lineup"].get("Lineup"):
            return None
        if _from_today(record["recorded_at"], now) is None:
            return None
        try:
            tipoffs = self.day_tipoffs(now)
        except ScheduleUnavailable as exc:
            logger.warning("Lineup check skipped: the schedule is unavailable (%s).", exc)
            return None
        # The lineup's teams are the slate's, which can start after the day's first game.
        tips = [tipoffs[team] for team in record["teams"] if team in tipoffs]
        if not tips:
            return None
        slate = SlateWindow(first_tip=min(tips), last_tip=max(tips))
        if not in_pre_tip_window(slate, now) or record["sent_slate"] == slate.slate_key:
            return None
        return slate

    def _out_of_date(self, now: datetime) -> bool:
        check = self.etr_check
        if check is None or not check.missed:
            return False
        return check.succeeded_at is None or now - check.succeeded_at >= STALE_AFTER

    def _check(
        self,
        metric_state: MetricNotificationState,
        baseline: LineupResult | None,
        projections: ProjectionSnapshot | None,
    ) -> bool:
        """Send the message that is due, if any; True when it takes the place of the ETR alert.

        ``baseline`` is set when the players changed in this run. ``projections`` is this run's
        snapshot, or ``None`` for a saved lineup.
        """
        if not self._enabled():
            return False
        now = self.clock()
        slate = self._due_slate(metric_state, now)
        record = metric_state.get("lineup_check")
        if slate is None or record is None:
            return False
        if self._out_of_date(now):
            self._send_out_of_date(metric_state, slate)
            return False
        unsent = record["unsent_swaps"]
        if unsent is not None:
            baseline = unsent["baseline"]
            projections = unsent["projections"] if projections is None else projections
        if baseline and compare_optos(ETR.key, baseline, metric_state["current_lineup"]).has_swaps:
            self._send_swaps(metric_state, slate, baseline, projections or {})
            return True
        self._send_unchanged(metric_state, slate, now)
        return False

    def _send(self, metric_state: MetricNotificationState, slate: SlateWindow, message: LineupCheckMessage) -> bool:
        """Send ``message`` and, once delivered, record that this slate has had its check."""
        logger.info(message.text)
        delivered = deliver(
            self.bot,
            split_discord_notification(message.text),
            components=[message.container] if self.settings.discord_components_v2 else None,
            notification_name="Lineup check",
            logger=logger,
        )
        record = metric_state.get("lineup_check")
        if delivered and record is not None:
            record["sent_slate"] = slate.slate_key
            record["unsent_swaps"] = None
        return delivered

    def _updated_at(self, metric_state: MetricNotificationState) -> datetime | None:
        record = metric_state.get("lineup_check")
        return _moment(record["projections_at"]) if record else None

    def _send_out_of_date(self, metric_state: MetricNotificationState, slate: SlateWindow) -> None:
        if self.stale_alerted(slate.slate_key):
            logger.info("Lineup check not sent: the ETR alert already said this slate is stale going into lock.")
            return
        message = out_of_date_message(
            first_game=slate.first_tip,
            updated_at=self._updated_at(metric_state),
            dashboard_url=self.settings.dashboard_url,
        )
        self._send(metric_state, slate, message)

    def _send_unchanged(self, metric_state: MetricNotificationState, slate: SlateWindow, now: datetime) -> None:
        lineup = metric_state["current_lineup"]
        names = [player["Name"] for player in lineup.get("Lineup", [])]
        shown = display_names(names)
        record = metric_state.get("lineup_check")
        message = unchanged_message(
            first_game=slate.first_tip,
            total=opto_total(lineup, ETR.key),
            names=[shown[name] for name in names],
            changed_at=_from_today(record["players_changed_at"], now) if record else None,
            updated_at=self._updated_at(metric_state),
            etr_check=self.etr_check,
            dashboard_url=self.settings.dashboard_url,
        )
        self._send(metric_state, slate, message)

    def _send_swaps(
        self,
        metric_state: MetricNotificationState,
        slate: SlateWindow,
        baseline: LineupResult,
        projections: ProjectionSnapshot,
    ) -> None:
        """The check in place of the ETR alert: the alert's baseline moves on, or the change stays unsent."""
        lineup = metric_state["current_lineup"]
        comparison = compare_optos(ETR.key, baseline, lineup)
        names_out = [player["Name"] for player in comparison.swaps_out]
        names_in = [player["Name"] for player in comparison.swaps_in]
        shown = display_names([player["Name"] for player in lineup.get("Lineup", [])] + names_out)
        message = swaps_message(
            first_game=slate.first_tip,
            total=comparison.total,
            names_out=[shown[name] for name in names_out],
            names_in=[shown[name] for name in names_in],
            updated_at=self._updated_at(metric_state),
            etr_check=self.etr_check,
            dashboard_url=self.settings.dashboard_url,
        )
        if self._send(metric_state, slate, message):
            move_baseline(metric_state, lineup, projections)
            return
        metric_state["undelivered"] = True
        record = metric_state.get("lineup_check")
        if record is not None:
            record["unsent_swaps"] = {"baseline": baseline, "projections": projections}
