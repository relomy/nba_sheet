"""A slate with made-up players, run through the notifications run and the Lineup check's saved path."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

from dfs_common.discord import WebhookSender

from nba_sheet.services.etr_outcome import LastEtrCheck
from nba_sheet.services.lineup_check import LineupCheck
from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore
from nba_sheet.services.metrics import ETR
from nba_sheet.services.notification_settings import NotificationSettings
from nba_sheet.services.slate_window import ScheduleUnavailable
from nba_sheet.services.types import LineupEntry, LineupResult, MetricNotificationState, OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import FixedClock, RecordingSender, lineup_entry, opto
from tests.notifications_pipeline_helpers import run_pipeline

SLOTS = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
LINEUP = ("Al Alder", "Bo Birch", "Cy Cedar", "Di Dogwood", "Ed Elm", "Cal Winter", "Gus Gum", "Hy Hazel")
TWO_SWAPS = ("Al Alder", "Ivy Ilex", "Cy Cedar", "Di Dogwood", "Ed Elm", "Dee Winter", "Gus Gum", "Hy Hazel")
"""``LINEUP`` with Bo Birch and Cal Winter swapped for Ivy Ilex and Dee Winter."""

POINTS = {name: 30.0 for name in (*LINEUP, *TWO_SWAPS)} | {"Hy Hazel": 44.3, "Ivy Ilex": 29.6}


def at(hour: int, minute: int = 0) -> datetime:
    """A time of day on the slate's date, given in US Eastern (daylight time)."""
    return datetime(2026, 3, 22, hour + 4, minute, tzinfo=UTC)


FIRST_GAME = at(19)
TIPOFFS = {"EAR": at(13), "AAA": FIRST_GAME, "BBB": at(19, 30)}
"""EAR tips off in the afternoon and is not in the slate."""


def _entry(name: str, slot: str) -> LineupEntry:
    team = "AAA" if slot in ("PG", "SG") else "BBB"
    return lineup_entry(ETR.key, name, slot, POINTS[name], team=team)


def _table() -> ProjectionTable:
    return {
        name: {"Name": name, "Team": "AAA" if name in LINEUP[:2] else "BBB", "DK Points": points, "Minutes": 30}
        for name, points in POINTS.items()
    }


class Slate:
    """One slate's runs against a state file. Set the attributes to shape the next run."""

    def __init__(self, tmp_path: Path) -> None:
        self.store = JsonFileNotificationStateStore(tmp_path / "optimized_lineups.json")
        self.bot = RecordingSender()
        self.clock = FixedClock(at(16, 10))
        self.tipoffs: Mapping[str, datetime] | None = TIPOFFS  # None: the schedule is unavailable
        self.schedule_reads = 0
        self.schedule_error: Exception | None = None  # raised instead of reading the schedule
        self.etr_check: LastEtrCheck | None = LastEtrCheck(missed=False, succeeded_at=at(18, 44))
        self.projections_at: datetime | None = at(18, 42)
        self.stale_alerted: list[str] = []
        self.settings: dict[str, Any] = {}
        self.may_send = True  # False: the run could not take the run lock

    def _day_tipoffs(self, _now: datetime) -> Mapping[str, datetime]:
        self.schedule_reads += 1
        if self.schedule_error is not None:
            raise self.schedule_error
        if self.tipoffs is None:
            raise ScheduleUnavailable("no schedule")
        return self.tipoffs

    def check(self) -> LineupCheck:
        settings = NotificationSettings(notify_lineups={ETR.key: True}, discord_components_v2=False)
        return LineupCheck(
            settings=replace(settings, **self.settings),
            bot=cast(WebhookSender, self.bot),
            clock=self.clock,
            day_tipoffs=self._day_tipoffs,
            etr_check=self.etr_check,
            projections_at=self.projections_at,
            stale_alerted=lambda slate: slate in self.stale_alerted,
            may_send=self.may_send,
        )

    def full_run(self, names: tuple[str, ...] = LINEUP) -> None:
        """A run that computes a new ETR lineup of ``names``."""
        self._run({ETR.key: opto(ETR.key, [_entry(n, s) for n, s in zip(names, SLOTS, strict=True)])})

    def run_without_etr_lineup(self, optimal: OptimalLineups, *, etr_data_available: bool = True) -> None:
        """A run with new data whose solve gave no ETR lineup."""
        self._run(optimal, etr_data_available=etr_data_available)

    def _run(self, optimal: OptimalLineups, *, etr_data_available: bool = True) -> None:
        settings = self.check().settings
        run_pipeline(
            optimal,
            self.bot,
            notify_lineups=settings.notify_lineups,
            send_notifications=settings.send_notifications,
            discord_components_v2=settings.discord_components_v2,
            state_store=self.store,
            now=self.clock.now,
            etr_dict=_table(),
            etr_data_available=etr_data_available,
            lineup_check=self.check(),
        )

    def saved_run(self) -> None:
        """A run with nothing new."""
        self.check().check_saved(self.store)

    def morning_then(self, now: datetime) -> None:
        """An earlier run that computed ``LINEUP``, its alert forgotten, then the clock at ``now``."""
        self.full_run()
        self.bot.messages.clear()
        self.bot.components.clear()
        self.clock.now = now

    def etr_state(self) -> MetricNotificationState:
        return self.store.load()[ETR.key]

    def names_in(self, state_key: Literal["current_lineup", "last_notified_lineup"]) -> list[str]:
        return [player["Name"] for player in cast(LineupResult, self.etr_state()[state_key])["Lineup"]]

    def check_messages(self) -> list[str]:
        return [message for message in self.bot.messages if "Lineup check" in message]
