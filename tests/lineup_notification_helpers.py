"""Test helpers for the lineup notifications entry point: state store, sender, clock, and Opto builders."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import cast

from dfs_common.discord import WebhookSendError

from nba_sheet.services.discord_notification_builder import MOBILE_LINE_WIDTH
from nba_sheet.services.lineup_notification_rendering import display_width
from nba_sheet.services.types import LineupEntry, LineupResult, NotificationStateByMetric, ProjectionTable

FIXED_NOW = datetime(2026, 3, 22, 18, 0, tzinfo=timezone.utc)


class InMemoryNotificationStateStore:
    """Holds notification state in memory. Copies on load and save, as a file would."""

    def __init__(self, state: NotificationStateByMetric | None = None) -> None:
        self._state: NotificationStateByMetric = copy.deepcopy(state) if state else {}

    def load(self) -> NotificationStateByMetric:
        return copy.deepcopy(self._state)

    def save(self, state: NotificationStateByMetric) -> None:
        self._state = copy.deepcopy(state)


class RecordingSender:
    """Records sent messages, failing the test if one has a code-block line wider than the mobile budget.

    ``fail_on_calls`` lists the 1-based send calls that raise ``WebhookSendError`` instead of sending.
    """

    def __init__(self, *, fail_on_calls: tuple[int, ...] = ()) -> None:
        self.messages: list[str] = []
        self.failed_messages: list[str] = []
        self._fail_on_calls = fail_on_calls
        self._calls = 0

    def send_message(self, message: str) -> None:
        assert_code_block_lines_fit_budget(message)
        self._calls += 1
        if self._calls in self._fail_on_calls:
            self.failed_messages.append(message)
            raise WebhookSendError(f"send {self._calls} failed")
        self.messages.append(message)


class FixedClock:
    def __init__(self, now: datetime = FIXED_NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def projection_table(rows: dict[str, tuple[float, float]], field: str = "DK Points") -> ProjectionTable:
    """A projection table from ``{name: (projected points, minutes)}``; ``field`` is the Projection field."""
    return cast(
        ProjectionTable, {name: {"Name": name, field: pts, "Minutes": mins} for name, (pts, mins) in rows.items()}
    )


def lineup_entry(
    metric: str,
    name: str,
    position: str,
    points: float,
    *,
    team: str = "MIN",
    salary: int = 5000,
    minutes: float = 30.0,
) -> LineupEntry:
    """One Opto slot, with ``points`` under the Metric key."""
    return cast(
        LineupEntry,
        {"Name": name, "Position": position, "Team": team, "Salary": salary, "Minutes": minutes, metric: points},
    )


def opto(
    metric: str,
    entries: list[LineupEntry],
    *,
    total_salary: int | None = None,
    total_points: float | None = None,
) -> LineupResult:
    """An Opto for ``metric``. Totals are the sums over ``entries`` unless given."""
    return cast(
        LineupResult,
        {
            "Lineup": entries,
            "Total Salary": sum(entry["Salary"] for entry in entries) if total_salary is None else total_salary,
            f"Total {metric}": (
                sum(float(cast(float, entry[metric])) for entry in entries) if total_points is None else total_points
            ),
        },
    )


def opto_from_table(
    metric: str, table: ProjectionTable, slots: list[tuple[str, str]], field: str = "DK Points"
) -> LineupResult:
    """An Opto filling ``slots`` (``(position, name)``) from ``table``, taking points from ``field``."""
    return opto(
        metric,
        [
            lineup_entry(metric, name, position, float(table[name][field]), minutes=float(table[name]["Minutes"]))
            for position, name in slots
        ],
    )


def assert_code_block_lines_fit_budget(message: str) -> None:
    """Assert every line inside a code fence is within the mobile line-width budget."""
    inside = False
    for line in message.splitlines():
        if line.startswith("```"):
            inside = not inside
        elif inside:
            assert display_width(line) <= MOBILE_LINE_WIDTH, f"{line!r} exceeds {MOBILE_LINE_WIDTH} columns"
