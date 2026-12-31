"""The latest ETR check that reporting hands on to the Lineup check (docs/lineup-check.md)."""

from datetime import UTC, datetime, timedelta

import pytest

from nba_sheet.services.etr_cooldown import CooldownDecision, EtrCooldown
from nba_sheet.services.etr_outcome import Delivered, EtrUpdate, Failed, LastEtrCheck, NotAttempted
from nba_sheet.services.etr_status import EtrStatus
from nba_sheet.services.implementations.etr.browser_login import acquire_lock
from nba_sheet.services.providers.models import ProviderFetchResult
from tests.etr_helpers import FakeClock

pytestmark = pytest.mark.usefixtures("frozen_now")

START = datetime(2026, 12, 12, 17, 0, tzinfo=UTC)
LATER = START + timedelta(minutes=10)


def _delivered(via="requests") -> EtrUpdate:
    return EtrUpdate(True, START, False, Delivered(via=via, projections=ProviderFetchResult(records={})))


def _update(outcome) -> EtrUpdate:
    return EtrUpdate(False, START, False, outcome)


class _Etr:
    def __init__(self, tmp_path) -> None:
        self.clock = FakeClock(START)
        self.path = tmp_path / "etr_status.json"
        self.status = EtrStatus(self.path, self.clock)
        self.cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", self.clock)

    def report(self, update: EtrUpdate) -> LastEtrCheck | None:
        return self.status.report_nba(self.cooldown, update)


@pytest.fixture
def etr(tmp_path):
    etr = _Etr(tmp_path)
    assert etr.report(_delivered()) == LastEtrCheck(missed=False, succeeded_at=START)
    etr.clock.now = LATER
    return etr


def test_a_failed_check_is_missed_and_keeps_the_last_successful_time(etr):
    etr.cooldown.record_failure("error")

    assert etr.report(_update(Failed("error"))) == LastEtrCheck(missed=True, succeeded_at=START)


def test_a_run_held_back_by_a_cooldown_is_missed(etr):
    etr.cooldown.record_failure("error")

    skipped = _update(NotAttempted(CooldownDecision(False, "error")))

    assert etr.report(skipped) == LastEtrCheck(missed=True, succeeded_at=START)


def test_a_run_skipped_with_no_cooldown_is_not_missed(etr):
    skipped = _update(NotAttempted(CooldownDecision(False, "min_interval")))

    assert etr.report(skipped) == LastEtrCheck(missed=False, succeeded_at=START)


def test_a_delivery_over_the_browser_during_a_cooldown_is_not_missed(etr):
    etr.cooldown.record_failure("error")
    etr.cooldown.record_browser_delivery()

    assert etr.report(_delivered("browser")) == LastEtrCheck(missed=False, succeeded_at=LATER)


def test_the_check_is_still_known_when_another_run_holds_the_status_file(etr):
    held = acquire_lock(str(etr.path.with_suffix(".lock")))
    etr.cooldown.record_failure("error")

    assert held is not None
    with held:
        assert etr.report(_update(Failed("error"))) == LastEtrCheck(missed=True, succeeded_at=START)
