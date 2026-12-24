import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import pytest

import nba_sheet.services.run_setup as setup_mod
from nba_sheet.services.etr_cooldown import EtrCooldown
from nba_sheet.services.slate_window import SlateWindow
from tests.clock_lock import FIXED_NOW
from tests.etr_helpers import FakeClock

pytestmark = pytest.mark.usefixtures("frozen_now")

FIRST = datetime(2026, 12, 12, 23, 0, tzinfo=UTC)
LAST = datetime(2026, 12, 13, 3, 0, tzinfo=UTC)
WINDOW = SlateWindow(first_tip=FIRST, last_tip=LAST)
MIN = timedelta(minutes=1)
IN_PRE_TIP = FIRST - 10 * MIN
BEFORE_PRE_TIP = FIRST - 16 * MIN


class _Slate:
    """Schedule source: one window, or None for no games; follows the Eastern date via `window`."""

    def __init__(self, window: SlateWindow | None = WINDOW) -> None:
        self.window = window

    def __call__(self, _now: datetime) -> SlateWindow | None:
        return self.window


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(IN_PRE_TIP)


@pytest.fixture
def slate() -> _Slate:
    return _Slate()


def _cooldown(tmp_path, clock, slate) -> EtrCooldown:
    return EtrCooldown(tmp_path / "etr_cooldown.json", clock, slate)


def _state(tmp_path) -> dict:
    return json.loads((tmp_path / "etr_cooldown.json").read_text())


def _blocked_by_cooldown(tmp_path, clock, slate) -> None:
    """A failed fetch 30 min before first tip leaves the slate cooldown active at pre-tip."""
    clock.now = FIRST - 30 * MIN
    cooldown = _cooldown(tmp_path, clock, slate)
    assert cooldown.begin().allowed
    cooldown.record_failure("error")
    clock.now = IN_PRE_TIP


def test_pre_tip_window_overrides_an_active_cooldown_once(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    assert _state(tmp_path)["do_not_contact_before"] is not None

    first = _cooldown(tmp_path, clock, slate).begin()
    assert (first.allowed, first.pre_tip_override) == (True, True)

    clock.now = IN_PRE_TIP + 1 * MIN
    second = _cooldown(tmp_path, clock, slate).begin()
    assert not second.allowed
    assert not second.pre_tip_override


@pytest.mark.parametrize(
    ("category", "resume"),
    [
        ("account_blocked", FIRST - 30 * MIN + timedelta(hours=12)),
        ("locked_out", FIRST - 30 * MIN + timedelta(hours=12)),
        ("rate_limited", FIRST - 30 * MIN + timedelta(hours=4)),
        ("response_uninspectable", FIRST),
    ],
)
def test_pre_tip_attempt_respects_terminal_cooldown(tmp_path, clock, slate, category, resume) -> None:
    clock.now = FIRST - 30 * MIN
    cooldown = _cooldown(tmp_path, clock, slate)
    assert cooldown.begin().allowed
    assert cooldown.record_failure(category)
    clock.now = IN_PRE_TIP

    decision = _cooldown(tmp_path, clock, slate).begin()

    assert (decision.allowed, decision.category, decision.until) == (False, category, resume)
    assert not decision.pre_tip_override
    assert _state(tmp_path)["pre_tip_attempt_slate"] is None


def test_pre_tip_window_overrides_the_minimum_interval(tmp_path, clock, slate) -> None:
    clock.now = BEFORE_PRE_TIP
    assert _cooldown(tmp_path, clock, slate).begin().allowed  # normal attempt, no override
    assert _state(tmp_path)["pre_tip_attempt_slate"] is None

    clock.now = FIRST - 14 * MIN  # 2 min later: inside the 15 min interval, inside the pre-tip window
    decision = _cooldown(tmp_path, clock, slate).begin()
    assert (decision.allowed, decision.pre_tip_override) == (True, True)


def test_no_override_when_ordinary_attempt_is_allowed(tmp_path, clock, slate) -> None:
    decision = _cooldown(tmp_path, clock, slate).begin()
    assert (decision.allowed, decision.pre_tip_override) == (True, False)
    assert _state(tmp_path)["pre_tip_attempt_slate"] is None


def test_no_override_before_the_pre_tip_window(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    clock.now = BEFORE_PRE_TIP
    assert not _cooldown(tmp_path, clock, slate).begin().allowed


def test_no_override_at_or_after_first_tip_inside_the_slate(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    clock.now = FIRST
    decision = _cooldown(tmp_path, clock, slate).begin()
    assert not decision.pre_tip_override


def test_no_override_after_last_tip(tmp_path, clock, slate) -> None:
    clock.now = LAST + 1 * MIN
    decision = _cooldown(tmp_path, clock, slate).begin()
    assert (decision.allowed, decision.pre_tip_override) == (False, False)


def test_no_override_on_a_no_games_day(tmp_path, clock) -> None:
    slate = _Slate(None)
    _cooldown(tmp_path, clock, slate).begin()
    clock.now = IN_PRE_TIP + 1 * MIN
    decision = _cooldown(tmp_path, clock, slate).begin()
    assert (decision.allowed, decision.pre_tip_override) == (False, False)


def test_marker_resets_for_the_next_slate(tmp_path, clock, slate) -> None:
    clock.now = FIRST - 14 * MIN
    cooldown = _cooldown(tmp_path, clock, slate)
    cooldown.begin()
    cooldown.record_failure("error")
    clock.now = FIRST - 13 * MIN
    assert _cooldown(tmp_path, clock, slate).begin().pre_tip_override is True
    clock.now = FIRST - 12 * MIN
    assert _cooldown(tmp_path, clock, slate).begin().pre_tip_override is False  # used today

    day = timedelta(days=1)
    tomorrow = _Slate(SlateWindow(first_tip=FIRST + day, last_tip=LAST + day))
    clock.now = FIRST + day - 30 * MIN
    next_day = _cooldown(tmp_path, clock, tomorrow)
    assert next_day.begin().allowed
    next_day.record_failure("error")
    clock.now = FIRST + day - 10 * MIN
    decision = _cooldown(tmp_path, clock, tomorrow).begin()
    assert decision.pre_tip_override is True


@pytest.mark.parametrize("bad", [123, ["x"], {"a": 1}, True])
def test_corrupt_marker_defaults_to_unused(tmp_path, clock, slate, bad, caplog) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    state = _state(tmp_path)
    state["pre_tip_attempt_slate"] = bad
    (tmp_path / "etr_cooldown.json").write_text(json.dumps(state))
    with caplog.at_level(logging.WARNING):
        assert _cooldown(tmp_path, clock, slate).begin().pre_tip_override is True


def test_state_without_the_marker_loads_as_unused(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    state = _state(tmp_path)
    state.pop("pre_tip_attempt_slate", None)
    state.pop("pre_tip_attempt_failed", None)
    (tmp_path / "etr_cooldown.json").write_text(json.dumps(state))
    assert _cooldown(tmp_path, clock, slate).begin().pre_tip_override is True
    assert _state(tmp_path)["version"] == 1


def test_marker_persists_across_invocations(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    _cooldown(tmp_path, clock, slate).begin()
    assert _state(tmp_path)["pre_tip_attempt_slate"] == "2026-12-12"


def test_failed_override_attempt_counts_as_a_failure_and_is_readable(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    before = _state(tmp_path)["failure_count"]
    cooldown = _cooldown(tmp_path, clock, slate)
    cooldown.begin()
    assert cooldown.pre_tip_attempt_failed() is False  # no outcome yet
    cooldown.record_failure("unusable_projections")
    assert cooldown.pre_tip_attempt_failed() is True
    assert _state(tmp_path)["failure_count"] == before + 1
    assert _cooldown(tmp_path, clock, slate).pre_tip_attempt_failed() is True  # persisted


def test_successful_override_attempt_clears_the_cooldown(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    cooldown = _cooldown(tmp_path, clock, slate)
    cooldown.begin()
    cooldown.record_success()
    state = _state(tmp_path)
    assert (state["failure_count"], state["do_not_contact_before"]) == (0, None)
    assert cooldown.pre_tip_attempt_failed() is False


def test_failure_of_an_ordinary_attempt_is_not_a_pre_tip_failure(tmp_path, clock, slate) -> None:
    clock.now = FIRST - 3 * 60 * MIN
    cooldown = _cooldown(tmp_path, clock, slate)
    cooldown.begin()
    cooldown.record_failure("unusable_projections")
    assert cooldown.pre_tip_attempt_failed() is False


def test_peek_reports_the_override_and_writes_nothing(tmp_path, clock, slate) -> None:
    _blocked_by_cooldown(tmp_path, clock, slate)
    path = tmp_path / "etr_cooldown.json"
    before = path.read_text()
    peeked = _cooldown(tmp_path, clock, slate).peek()
    assert (peeked.allowed, peeked.pre_tip_override) == (True, True)
    assert path.read_text() == before
    assert _cooldown(tmp_path, clock, slate).peek() == peeked  # still unused

    begun = _cooldown(tmp_path, clock, slate).begin()
    assert (begun.allowed, begun.pre_tip_override) == (peeked.allowed, peeked.pre_tip_override)
    after = _cooldown(tmp_path, clock, slate).peek()
    assert not after.allowed


class _FakeLogin:
    attempts = 0

    def __init__(self, *_args, **_kwargs) -> None:
        self.is_logged_in = False
        self.account_blocked = False

    def login(self) -> None:
        type(self).attempts += 1


def test_override_also_bypasses_a_login_failure_cooldown(tmp_path, clock, slate) -> None:
    _FakeLogin.attempts = 0
    _blocked_by_cooldown(tmp_path, clock, slate)
    clock.now = FIRST - 30 * MIN
    cooldown = _cooldown(tmp_path, clock, slate)
    cooldown.begin()
    cooldown.record_login_failure()
    assert not _cooldown(tmp_path, clock, slate).peek().allowed

    clock.now = IN_PRE_TIP
    cooldown = _cooldown(tmp_path, clock, slate)
    decision = cooldown.begin()
    setup_mod.login_etr(
        "u",
        "p",
        logging.getLogger("t"),
        decision,
        cooldown,
        now=lambda: FIXED_NOW,
        service_factory=cast(Any, _FakeLogin),
    )
    assert _FakeLogin.attempts == 1
