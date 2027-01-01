"""The Lineup check: one message per slate, shortly before its first game, on the ETR lineup.

A run with a new ETR lineup hands it to ``check_new_lineup``. A run with nothing new or no ETR data
calls ``check_saved``, and one whose ETR data gave no lineup calls ``set_aside_saved``.
Neither contacts ETR. What the check needs from one run to the next is in the ETR notification state.
Nothing that goes wrong in here reaches the caller: the check is an extra message, and the run goes on.
The messages and the timing are described in ``docs/lineup-check.md``.
"""

from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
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
from nba_sheet.services.opto_comparison import OptoComparison, compare_optos, opto_total, same_player_names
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
    unsent: ProjectionSnapshot | None,
    etr_table: ProjectionTable,
    projections_at: datetime | None,
) -> LineupCheckState:
    """What the run at ``now`` leaves for later runs."""
    return {
        "recorded_at": now.isoformat(),
        "players_changed_at": now.isoformat() if changed else record and record["players_changed_at"],
        "teams": sorted({str(player.get("Team") or "").upper() for player in etr_table.values()} - {""}),
        "projections_at": projections_at.isoformat() if projections_at else None,
        "unsent_projections": unsent,
        "sent_slate": record and record["sent_slate"],
    }


def _left_to_the_alert(
    metric_state: MetricNotificationState, record: LineupCheckState, *, changed: bool, first_of_day: bool
) -> bool:
    """Whether this run's ETR alert sends without the check, which then waits for the next run."""
    if changed and (first_of_day or not metric_state["last_notified_lineup"]):
        return True  # nobody has an earlier lineup to check, so the alert announces this one
    # An earlier run's alert is still owed. A swaps message of the check's own is not: the check retries it.
    failed_alert = metric_state["undelivered"] and record["unsent_projections"] is None
    return failed_alert or metric_state["pending_bootstrap_notification"]


@contextmanager
def _logging_failures() -> Generator[None]:
    try:
        yield
    except Exception:
        logger.exception("LINEUP_CHECK_FAILED")


@dataclass(frozen=True)
class LineupCheck:
    """One run's Lineup check.

    ``clock`` is read when the check is decided, which can be minutes after the run started.
    ``etr_check`` is the latest ETR check (``None`` if unknown), ``projections_at`` ETR's update time
    for this run's projections (``None`` if unknown), and ``stale_alerted`` says whether the ETR alerts
    already told the channel that a slate is stale going into lock. With ``may_send`` False the run
    records its lineup and sends nothing. ``change_pending`` says the saved lineup was not solved with the
    current locked and ignored players, so it is not vouched for.
    """

    settings: NotificationSettings
    bot: WebhookSender
    clock: Now
    day_tipoffs: DayTipoffs
    etr_check: LastEtrCheck | None
    projections_at: datetime | None
    stale_alerted: Callable[[str], bool]
    may_send: bool = True
    change_pending: bool = False

    def check_new_lineup(
        self,
        metric_state: MetricNotificationState,
        *,
        previous: LineupResult,
        etr_table: ProjectionTable,
        projections: ProjectionSnapshot,
    ) -> bool:
        """Record this run's ETR lineup and send the check if it is due.

        ``metric_state`` already holds the new lineup and ``previous`` is the lineup before it. True
        when the check takes the place of this run's ETR alert.
        """
        with _logging_failures():
            now = self.clock()
            record = metric_state.get("lineup_check")
            names = metric_state["current_lineup"].get("Lineup", [])
            changed = not same_player_names(previous.get("Lineup", []), names)
            first_of_day = record is None or _from_today(record["recorded_at"], now) is None
            # A failed swaps message is retried only on its day and only while the alert is still undelivered.
            retry = record is not None and not first_of_day and metric_state["undelivered"]
            record = metric_state["lineup_check"] = _next_record(
                record,
                now,
                changed=changed,
                unsent=record["unsent_projections"] if record and retry else None,
                etr_table=etr_table,
                projections_at=self.projections_at,
            )
            if _left_to_the_alert(metric_state, record, changed=changed, first_of_day=first_of_day):
                return False
            return self._check(metric_state, changed=changed, projections=projections)
        return False

    def check_saved(self, state_store: NotificationStateStore) -> None:
        """Send the check from the saved lineup, for a run with nothing new or no ETR data.

        The caller holds the run lock alone, so no other run is about to change that lineup.
        """
        with _logging_failures():
            state = state_store.load()
            metric_state = state.get(ETR.key)
            if metric_state is None or metric_state.get("lineup_check") is None:
                return
            before = copy.deepcopy(metric_state)
            self._check(metric_state, changed=False, projections=None)
            if metric_state != before:
                state_store.save(state)

    def set_aside_saved(self, state_store: NotificationStateStore) -> None:
        """For a run whose projections gave no ETR lineup: the saved one no longer stands for them.

        Without teams there is no slate to check, until a later run records a lineup again.
        """
        with _logging_failures():
            state = state_store.load()
            metric_state = state.get(ETR.key)
            record = metric_state.get("lineup_check") if metric_state else None
            if record is not None:
                record["teams"] = []
                state_store.save(state)

    def _enabled(self) -> bool:
        notify = {**default_notify_lineups(), **self.settings.notify_lineups}
        return bool(
            self.may_send
            and self.settings.send_notifications
            and notify[ETR.key]
            and self.settings.lineup_check_notification_enabled
        )

    def _due(self, metric_state: MetricNotificationState, now: datetime) -> tuple[SlateWindow, LineupCheckState] | None:
        """The slate to check now: 15 minutes before its first game, with today's lineup not yet checked."""
        record = metric_state.get("lineup_check")
        if record is None or not metric_state["current_lineup"].get("Lineup"):
            return None
        if _from_today(record["recorded_at"], now) is None or record["sent_slate"] == _eastern_date(now).isoformat():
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
        return (slate, record) if in_pre_tip_window(slate, now) else None

    def _out_of_date(self, now: datetime) -> bool:
        check = self.etr_check
        if check is None or check.succeeded_at is None:
            return True
        return now - check.succeeded_at >= STALE_AFTER

    def _check(
        self, metric_state: MetricNotificationState, *, changed: bool, projections: ProjectionSnapshot | None
    ) -> bool:
        """Send the message that is due, if any; True when it takes the place of the ETR alert.

        ``changed`` says the players changed in this run. ``projections`` is this run's snapshot, or
        ``None`` for a saved lineup.
        """
        if not self._enabled():
            return False
        now = self.clock()
        due = self._due(metric_state, now)
        if due is None:
            return False
        slate, record = due
        if self._not_vouched_for(metric_state, slate, now, saved=projections is None):
            return False
        unsent = record["unsent_projections"] if metric_state["undelivered"] else None
        if not changed and unsent is None:
            self._send(metric_state, slate, self._unchanged(metric_state, slate, now))
            return False
        self._send_for_alert(metric_state, slate, now, projections if projections is not None else unsent or {})
        return True

    def _not_vouched_for(
        self, metric_state: MetricNotificationState, slate: SlateWindow, now: datetime, *, saved: bool
    ) -> bool:
        """Whether the lineup cannot be vouched for. With ETR's checks out of date, that sends the warning."""
        if self._out_of_date(now):
            self._send_out_of_date(metric_state, slate)
            return True
        if saved and self.change_pending:
            logger.info("Lineup check not sent: a locked or ignored player change is not in the saved lineup yet.")
            return True
        return False

    def _send_for_alert(
        self,
        metric_state: MetricNotificationState,
        slate: SlateWindow,
        now: datetime,
        projections: ProjectionSnapshot,
    ) -> None:
        """The check in place of the ETR alert: the alert's baseline moves on, or the change stays unsent.

        It reports the Swaps from the last lineup the channel saw, or none if the lineup is back to it.
        """
        lineup = metric_state["current_lineup"]
        comparison = compare_optos(ETR.key, metric_state["last_notified_lineup"], lineup)
        if comparison.has_swaps:
            message = self._swapped(metric_state, slate, comparison)
        else:
            message = self._unchanged(metric_state, slate, now)
        if self._send(metric_state, slate, message):
            move_baseline(metric_state, lineup, projections)
            return
        metric_state["undelivered"] = True
        record = metric_state.get("lineup_check")
        if record is not None:
            record["unsent_projections"] = projections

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
            record["unsent_projections"] = None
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

    def _unchanged(
        self, metric_state: MetricNotificationState, slate: SlateWindow, now: datetime
    ) -> LineupCheckMessage:
        lineup = metric_state["current_lineup"]
        names = [player["Name"] for player in lineup.get("Lineup", [])]
        shown = display_names(names)
        record = metric_state.get("lineup_check")
        return unchanged_message(
            first_game=slate.first_tip,
            total=opto_total(lineup, ETR.key),
            names=[shown[name] for name in names],
            changed_at=_from_today(record["players_changed_at"], now) if record else None,
            updated_at=self._updated_at(metric_state),
            etr_check=self.etr_check,
            dashboard_url=self.settings.dashboard_url,
        )

    def _swapped(
        self, metric_state: MetricNotificationState, slate: SlateWindow, comparison: OptoComparison
    ) -> LineupCheckMessage:
        names_out = [player["Name"] for player in comparison.swaps_out]
        names_in = [player["Name"] for player in comparison.swaps_in]
        shown = display_names([player["Name"] for player in comparison.new_players] + names_out)
        return swaps_message(
            first_game=slate.first_tip,
            total=comparison.total,
            names_out=[shown[name] for name in names_out],
            names_in=[shown[name] for name in names_in],
            updated_at=self._updated_at(metric_state),
            etr_check=self.etr_check,
            dashboard_url=self.settings.dashboard_url,
        )
