"""Daily limit on ETR sign-in attempts, shared by every ETR job and persisted between runs.

A sign-in attempt is one submission of the ETR credentials, by requests or by the browser. Each sport has its
own share of the day's total, so neither can use up the other's. The day is the US Eastern date.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from nba_sheet import config
from nba_sheet.services.file_handler import atomic_write_text

logger = logging.getLogger(__name__)

SignInSport = Literal["nba", "nfl"]
# A backstop against runaway sign-ins, not a schedule: normal days must never reach it. NBA's is about twice the
# 26 successful sign-ins of the busiest logged day; NFL's is about twice the 8 windows of its fullest day.
DAILY_LIMITS: dict[str, int] = {"nba": 50, "nfl": 15}
_EASTERN = ZoneInfo("America/New_York")


def _counts(text: str, day: str) -> dict[str, int]:
    """Today's attempts per sport. State that cannot be understood counts as a used-up day, healing tomorrow."""
    try:
        state = json.loads(text)
        if state["date"] != day:
            return dict.fromkeys(DAILY_LIMITS, 0)
        counts = {sport: state[sport] for sport in DAILY_LIMITS}
        if all(type(count) is int and count >= 0 for count in counts.values()):
            return counts
    except (ValueError, TypeError, KeyError):
        pass
    logger.warning("ETR sign-in count is unreadable; no more sign-ins today.")
    return dict(DAILY_LIMITS)


def take_sign_in(sport: SignInSport, now: datetime) -> bool:
    """Count one sign-in attempt before it is made. False when the limit is reached or it cannot be counted."""
    # Deferred: browser_login imports this module.
    from nba_sheet.services.implementations.etr.browser_login import acquire_lock

    path = config.etr_sign_ins_path()
    day = now.astimezone(_EASTERN).date().isoformat()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = acquire_lock(str(path.with_suffix(".lock")), wait_seconds=1)
        if lock is None:
            logger.warning("ETR sign-in skipped: the sign-in count is locked.")
            return False
        with lock:
            try:
                counts = _counts(path.read_text(encoding="utf-8"), day)
            except FileNotFoundError:
                counts = dict.fromkeys(DAILY_LIMITS, 0)
            allowed = counts[sport] < DAILY_LIMITS[sport]
            if allowed:
                counts[sport] += 1
            atomic_write_text(path, json.dumps({"date": day, **counts}))
    except (OSError, UnicodeDecodeError) as exc:
        logger.error("ETR sign-in skipped: the sign-in count could not be saved (%s).", type(exc).__name__)
        return False
    if allowed:
        logger.info("ETR sign-in attempt %d of %d for %s today.", counts[sport], DAILY_LIMITS[sport], sport)
    else:
        logger.warning("ETR sign-in skipped: the daily limit of %d for %s is reached.", DAILY_LIMITS[sport], sport)
    return allowed
