"""The one place production code reads the system clock, and the convention for how time flows.

**Rule:** an entry point (a CLI ``main``, a cron entry point, the start of a run) reads the clock once,
with ``clock.now()``, and passes ``now: datetime.datetime`` (tz-aware) down as a value. Internal
functions and constructors take that value, with no default; only entry points call ``clock.now``.
A :data:`Now` callable (``Callable[[], datetime.datetime]``) is for the one case where time must advance
within one long-lived object or call: today the cookie session (stamps and expiry checks), the ETR
cooldown (state written minutes after the run started) and the sheet's update stamp. Each parameter
that takes one says why in a comment.

Ruff's TID251 bans ``datetime.datetime.now``, ``datetime.datetime.utcnow``, ``datetime.date.today``
and ``time.time`` everywhere else (``time.monotonic`` is fine). The test suite locks :func:`now`
(``tests/clock_lock.py``).
"""

import datetime
from collections.abc import Callable

type Source = Callable[[datetime.tzinfo | None], datetime.datetime]
type Now = Callable[[], datetime.datetime]
"""A clock that advances: for a long-lived object that reads time repeatedly. Prefer passing a ``now`` value."""

_source: Source = datetime.datetime.now


def now(tz: datetime.tzinfo | None = None) -> datetime.datetime:
    """The current time in ``tz`` (naive local time for ``None``), like ``datetime.datetime.now``."""
    return _source(tz)


def replace_source(source: Source) -> Source:
    """Swap the function :func:`now` reads, returning the previous one. The test lock's hook."""
    global _source
    previous, _source = _source, source
    return previous
