"""Test adapters for the lineup notifications entry point: state store, sender and clock."""

from __future__ import annotations

import copy
from datetime import datetime, timezone

from nba_sheet.services.types import NotificationStateByMetric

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
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_message(self, message: str) -> None:
        self.messages.append(message)


class FixedClock:
    def __init__(self, now: datetime = FIXED_NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now
