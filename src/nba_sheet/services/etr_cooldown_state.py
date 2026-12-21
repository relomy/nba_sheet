"""Serialization and validation of persisted ETR cooldown state."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger("nba_sheet.services.etr_cooldown")

STATE_VERSION = 1


def _aware(value: Any) -> datetime:
    """Parse a timezone-aware ISO string; anything else is a ValueError (or TypeError)."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("naive timestamp")
    return parsed


@dataclass(frozen=True)
class CooldownState:
    """The persisted cooldown. Every field is validated on its own, so one bad field loses only itself."""

    failure_count: int = 0
    last_category: str | None = None
    last_attempt_at: datetime | None = None
    do_not_contact_before: datetime | None = None
    independent_failure: bool = False
    pre_tip_attempt_slate: str | None = None  # slate_key of the slate whose pre-tip attempt was used
    pre_tip_attempt_failed: bool = False  # that attempt ended in a failure
    alerted: bool = False  # a failure alert was sent for the current episode (cleared on recovery)
    stale_alerted_slate: str | None = None  # slate_key whose stale-into-lock alert was sent
    failing_alerted_slate: str | None = None  # slate_key whose failing alert was sent (one per slate)
    browser_delivered: bool = False  # the last outcome was a browser delivery, so projections are fresh

    @classmethod
    def from_json(cls, raw: dict[str, Any], source: Path) -> CooldownState:
        """Build from decoded JSON, dropping (and logging) each field that is invalid."""

        def field(name: str, parse: Callable[[Any], Any], default: Any) -> Any:
            value = raw.get(name)
            if value is None:
                return default
            try:
                return parse(value)
            except (ValueError, TypeError) as exc:
                logger.warning("ETR cooldown state at %s: ignoring invalid %s (%s).", source, name, exc)
                return default

        return cls(
            failure_count=field("failure_count", _count, 0),
            last_category=field("last_category", _text, None),
            last_attempt_at=field("last_attempt_at", _aware, None),
            do_not_contact_before=field("do_not_contact_before", _aware, None),
            independent_failure=field("independent_failure", _flag, False),
            pre_tip_attempt_slate=field("pre_tip_attempt_slate", _text, None),
            pre_tip_attempt_failed=field("pre_tip_attempt_failed", _flag, False),
            alerted=field("alerted", _flag, False),
            stale_alerted_slate=field("stale_alerted_slate", _text, None),
            failing_alerted_slate=field("failing_alerted_slate", _text, None),
            browser_delivered=field("browser_delivered", _flag, False),
        )

    def to_json(self) -> dict[str, Any]:
        def iso(value: datetime | None) -> str | None:
            return value.isoformat() if value is not None else None

        return {
            "version": STATE_VERSION,
            "failure_count": self.failure_count,
            "last_category": self.last_category,
            "last_attempt_at": iso(self.last_attempt_at),
            "do_not_contact_before": iso(self.do_not_contact_before),
            "independent_failure": self.independent_failure,
            "pre_tip_attempt_slate": self.pre_tip_attempt_slate,
            "pre_tip_attempt_failed": self.pre_tip_attempt_failed,
            "alerted": self.alerted,
            "stale_alerted_slate": self.stale_alerted_slate,
            "failing_alerted_slate": self.failing_alerted_slate,
            "browser_delivered": self.browser_delivered,
        }


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("not a non-negative integer")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError("not a string")
    return value


def _flag(value: Any) -> bool:
    if not isinstance(value, bool):
        raise TypeError("not a boolean")
    return value
