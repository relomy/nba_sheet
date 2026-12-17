"""``record_outcome`` writes each ETR outcome to a real ETR cooldown exactly one way."""

import json
import logging
from datetime import timedelta

import pytest

from nba_sheet.services.etr_cooldown import ACCOUNT_BLOCKED, AFTER_LAST_TIP, CooldownDecision, EtrCooldown
from nba_sheet.services.etr_outcome import Delivered, Failed, LockHeld, NotAttempted, NotPublished, record_outcome
from nba_sheet.services.providers.models import ProviderFetchResult
from tests.etr_helpers import T0, FakeClock

PROJECTIONS = ProviderFetchResult(records={})
LOGGER = logging.getLogger("etr-outcome-test")


def _failed_cooldown(tmp_path) -> tuple[EtrCooldown, dict]:
    cooldown = EtrCooldown(tmp_path / "etr_cooldown.json", FakeClock())
    cooldown.begin()
    cooldown.record_failure("error")
    return cooldown, json.loads((tmp_path / "etr_cooldown.json").read_text())


def _state(tmp_path) -> dict:
    return json.loads((tmp_path / "etr_cooldown.json").read_text())


@pytest.mark.parametrize("outcome", [Delivered("requests", PROJECTIONS), NotPublished()])
def test_requests_delivery_and_not_published_clear_the_cooldown(tmp_path, outcome) -> None:
    cooldown, _ = _failed_cooldown(tmp_path)
    record_outcome(cooldown, outcome, LOGGER)
    state = _state(tmp_path)
    assert (state["failure_count"], state["last_category"], state["do_not_contact_before"]) == (0, None, None)
    assert state["browser_delivered"] is False


def test_browser_delivery_marks_the_alerts_and_leaves_the_cooldown(tmp_path) -> None:
    cooldown, before = _failed_cooldown(tmp_path)
    record_outcome(cooldown, Delivered("browser", PROJECTIONS), LOGGER)
    state = _state(tmp_path)
    assert state["browser_delivered"] is True
    assert (state["failure_count"], state["do_not_contact_before"]) == (1, before["do_not_contact_before"])


def test_failure_extends_the_cooldown(tmp_path) -> None:
    cooldown, before = _failed_cooldown(tmp_path)
    record_outcome(cooldown, Failed(ACCOUNT_BLOCKED), LOGGER)
    state = _state(tmp_path)
    assert state["last_category"] == ACCOUNT_BLOCKED
    assert state["failure_count"] > before["failure_count"]


def test_lock_held_hands_back_the_pre_tip_attempt_without_counting_a_failure(tmp_path) -> None:
    cooldown, before = _failed_cooldown(tmp_path)
    record_outcome(cooldown, LockHeld(), LOGGER)
    assert _state(tmp_path)["failure_count"] == before["failure_count"]


def test_not_attempted_records_nothing(tmp_path) -> None:
    cooldown, before = _failed_cooldown(tmp_path)
    record_outcome(cooldown, NotAttempted(CooldownDecision(False, AFTER_LAST_TIP, T0 + timedelta(hours=1))), LOGGER)
    assert _state(tmp_path) == before


def test_no_projections_warns_except_for_not_published_and_not_attempted(tmp_path, caplog) -> None:
    cooldown, _ = _failed_cooldown(tmp_path)
    warned = {}
    for outcome in (
        Failed("error"),
        LockHeld(),
        NotPublished(),
        Delivered("requests", PROJECTIONS),
        NotAttempted(CooldownDecision(False)),
    ):
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=LOGGER.name):
            record_outcome(cooldown, outcome, LOGGER)
        warned[type(outcome).__name__] = "Failed to retrieve ETR projections." in caplog.text
    assert warned == {
        "Failed": True,
        "LockHeld": True,
        "NotPublished": False,
        "Delivered": False,
        "NotAttempted": False,
    }


def test_failed_save_is_logged_as_an_error(tmp_path, monkeypatch, caplog) -> None:
    cooldown, _ = _failed_cooldown(tmp_path)
    monkeypatch.setattr(EtrCooldown, "record_success", lambda _self: False)
    with caplog.at_level(logging.ERROR, logger=LOGGER.name):
        record_outcome(cooldown, Delivered("requests", PROJECTIONS), LOGGER)
    assert "ETR fetch outcome could not be recorded; the next run may contact ETR sooner than intended." in caplog.text
