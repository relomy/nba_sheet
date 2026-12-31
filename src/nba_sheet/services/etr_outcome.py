"""What one contact with ETR produced, and how it is written to the ETR cooldown.

Imports ``etr_cooldown`` only; the provider imports this module, never the reverse.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from nba_sheet.services.etr_cooldown import CooldownDecision, EtrCooldown

if TYPE_CHECKING:
    from nba_sheet.services.providers.models import ProviderFetchResult


@dataclass(frozen=True)
class Delivered:
    """Usable projections, fetched over the requests path or the browser fallback."""

    via: Literal["requests", "browser"]
    projections: ProviderFetchResult


@dataclass(frozen=True)
class NotPublished:
    """ETR answered over requests that the projections are not published yet."""


@dataclass(frozen=True)
class Failed:
    category: str


@dataclass(frozen=True)
class LockHeld:
    """The browser fallback produced neither projections nor a failure, e.g. another run holds its lock."""

    not_published: bool = False  # the browser did reach ETR's not-published page


@dataclass(frozen=True)
class NotAttempted:
    """The ETR cooldown denied contact."""

    decision: CooldownDecision


EtrOutcome = Delivered | NotPublished | Failed | LockHeld | NotAttempted


@dataclass(frozen=True)
class LastEtrCheck:
    """The latest ETR check, as the ETR status records it: whether a newer set could be looked for."""

    missed: bool  # the latest check failed, or a cooldown held this run's back
    succeeded_at: datetime | None  # the last successful check


@dataclass(frozen=True)
class EtrUpdate:
    changed: bool
    updated_at: datetime | None
    updated_at_is_fallback: bool
    outcome: EtrOutcome
    last_check: LastEtrCheck | None = None

    @property
    def projections(self) -> ProviderFetchResult | None:
        return self.outcome.projections if isinstance(self.outcome, Delivered) else None


def warn_unrecorded(saved: bool, what: str, logger: logging.Logger) -> None:
    if not saved:
        logger.error("ETR %s could not be recorded; the next run may contact ETR sooner than intended.", what)


def record_outcome(cooldown: EtrCooldown, outcome: EtrOutcome, logger: logging.Logger) -> None:
    """Write the outcome to the cooldown exactly one way; a not-attempted run records nothing."""
    match outcome:
        case NotAttempted():
            return
        case Delivered(via="browser"):
            warn_unrecorded(cooldown.record_browser_delivery(), "fetch outcome", logger)
        case Delivered() | NotPublished():  # NotPublished: ETR answered, so contact succeeded
            warn_unrecorded(cooldown.record_success(), "fetch outcome", logger)
        case Failed(category=category):
            warn_unrecorded(cooldown.record_failure(category), "fetch outcome", logger)
        case LockHeld():
            warn_unrecorded(cooldown.release_pre_tip(), "pre-tip release", logger)
    if not isinstance(outcome, Delivered | NotPublished):
        logger.warning("Failed to retrieve ETR projections.")
