"""Test helpers for the lineup notifications entry point: state store, sender, clock, and Opto builders."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import TypedDict, cast

from dfs_common.discord import WebhookSendError

from nba_sheet.services.discord_notification_builder import MOBILE_LINE_WIDTH
from nba_sheet.services.lineup_notification_rendering import display_width
from nba_sheet.services.notification_settings import NotificationSettings, TopNNotificationSettings
from nba_sheet.services.player_constraints import resolve_player_constraint_conflicts
from nba_sheet.services.topn_structure_notification_state import (
    default_notification_state,
    normalize_notification_state,
)
from nba_sheet.services.types import (
    LineupEntry,
    LineupResult,
    NotificationStateByMetric,
    NotifyLineups,
    ProjectionTable,
    TopNStructureNotificationState,
)

FIXED_NOW = datetime(2026, 3, 22, 18, 0, tzinfo=timezone.utc)


class InMemoryNotificationStateStore:
    """Holds notification state in memory. Copies on load and save, as a file would."""

    def __init__(self, state: NotificationStateByMetric | None = None) -> None:
        self._state: NotificationStateByMetric = copy.deepcopy(state) if state else {}

    def load(self) -> NotificationStateByMetric:
        return copy.deepcopy(self._state)

    def save(self, state: NotificationStateByMetric) -> None:
        self._state = copy.deepcopy(state)


class InMemoryTopNNotificationStateStore:
    """Holds Top-N notification state in memory. Normalizes on construct and save, and copies, as a file would."""

    def __init__(self, state: TopNStructureNotificationState | None = None) -> None:
        self._state = normalize_notification_state(copy.deepcopy(state)) if state else default_notification_state()

    def load(self) -> TopNStructureNotificationState:
        return copy.deepcopy(self._state)

    def save(self, state: TopNStructureNotificationState) -> None:
        self._state = normalize_notification_state(copy.deepcopy(state))


DISCORD_MAX_COMPONENTS = 40
"""Discord's limit on components in one Components V2 message, nested ones counted."""

DISCORD_MAX_TEXT_DISPLAY_CHARS = 4000
"""Discord's limit on the characters across all of a message's Text Displays."""

_TEXT_DISPLAY = 10


class RecordingSender:
    """Records sent messages and Components V2 payloads, failing the test on an over-budget one.

    Every code-block line, in a text message or a Text Display, must fit the mobile width budget, and
    a components payload must stay within Discord's component and text limits.

    ``fail_on_calls`` lists the 1-based send calls, counting ``send_message`` and ``send_components``
    together, that raise ``WebhookSendError`` instead of sending.
    """

    def __init__(self, *, fail_on_calls: tuple[int, ...] = ()) -> None:
        self.messages: list[str] = []
        self.failed_messages: list[str] = []
        self.components: list[list[dict]] = []
        self.failed_components: list[list[dict]] = []
        self._fail_on_calls = fail_on_calls
        self._calls = 0

    def _fails(self) -> bool:
        self._calls += 1
        return self._calls in self._fail_on_calls

    def send_message(self, message: str) -> None:
        assert_code_block_lines_fit_budget(message)
        if self._fails():
            self.failed_messages.append(message)
            raise WebhookSendError(f"send {self._calls} failed")
        self.messages.append(message)

    def send_components(self, components: list[dict]) -> None:
        assert_components_fit_discord_limits(components)
        for content in _text_display_contents(components):
            assert_code_block_lines_fit_budget(content)
        if self._fails():
            self.failed_components.append(copy.deepcopy(components))
            raise WebhookSendError(f"send {self._calls} failed")
        self.components.append(copy.deepcopy(components))


def _walk_components(components: list[dict]) -> list[dict]:
    """Every component in ``components``, nested children and Section accessories included."""
    found: list[dict] = []
    for component in components:
        found.append(component)
        found.extend(_walk_components(component.get("components", [])))
        if "accessory" in component:
            found.extend(_walk_components([component["accessory"]]))
    return found


def _text_display_contents(components: list[dict]) -> list[str]:
    return [c["content"] for c in _walk_components(components) if c.get("type") == _TEXT_DISPLAY]


def assert_components_fit_discord_limits(components: list[dict]) -> None:
    """Assert a Components V2 payload is within Discord's 40-component and 4,000-character limits."""
    count = len(_walk_components(components))
    assert count <= DISCORD_MAX_COMPONENTS, f"{count} components exceed {DISCORD_MAX_COMPONENTS}"
    chars = sum(len(content) for content in _text_display_contents(components))
    assert chars <= DISCORD_MAX_TEXT_DISPLAY_CHARS, f"{chars} Text Display characters exceed 4000"


def quiet_notification_settings(
    *,
    notify_lineups: NotifyLineups,
    send_notifications: bool = False,
    lineup_notification_delta_threshold: float = 0.0,
    discord_components_v2: bool = False,
    spreadsheet_id: str = "",
    topn: TopNNotificationSettings | None = None,
) -> NotificationSettings:
    """A test run's settings: sends off, text only and no Sheet button unless given; Top-N as configured."""
    return NotificationSettings(
        send_notifications=send_notifications,
        notify_lineups=notify_lineups,
        lineup_notification_delta_threshold=lineup_notification_delta_threshold,
        discord_components_v2=discord_components_v2,
        spreadsheet_id=spreadsheet_id,
        topn=topn or TopNNotificationSettings(),
    )


class PlayerConstraints(TypedDict):
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]


def player_constraints(required: list[str], ignored: list[str]) -> PlayerConstraints:
    """The Sheet's required and ignored players as setup hands them on: ignored overrides required."""
    required_players, ignored_players, constraint_conflicts = resolve_player_constraint_conflicts(required, ignored)
    return {
        "required_players": required_players,
        "ignored_players": ignored_players,
        "constraint_conflicts": constraint_conflicts,
    }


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
