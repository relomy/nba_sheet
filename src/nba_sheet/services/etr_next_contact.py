"""The answer of ``EtrCooldown.next_contact``, apart so ``etr_cooldown`` stays within the file budget."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from nba_sheet.services.etr_cooldown import CooldownDecision


class NextContact(NamedTuple):
    decision: CooldownDecision  # what ``peek`` would answer
    at: datetime | None  # the earliest time contact is then allowed; None when unknown
    held: bool  # a failure hold is active
