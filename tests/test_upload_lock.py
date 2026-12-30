"""One upload holds the running lock and one waits; a further request is turned away; a wait ends at the time limit."""

import signal
import threading
import time

import pytest

from nba_sheet.services.upload_lock import UploadCoalesced, UploadTimedOut, hold_slot, time_limit, upload_slot
from tests.snapshot_upload_helpers import lock_is_held

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

RUNNING = "snapshot_upload.running.lock"
WAITING = "snapshot_upload.waiting.lock"


def _wait_until_one_is_waiting():
    deadline = time.monotonic() + 10
    while not lock_is_held(WAITING) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert lock_is_held(WAITING)


def test_a_second_slot_waits_for_the_first_and_frees_its_waiting_place_once_it_runs():
    inside_second = []

    def second():
        with hold_slot():
            inside_second.append(lock_is_held(WAITING))

    thread = threading.Thread(target=second)
    with hold_slot():
        thread.start()
        _wait_until_one_is_waiting()
        assert inside_second == []
    thread.join(10)

    assert inside_second == [False]
    assert not lock_is_held(WAITING) and not lock_is_held(RUNNING)


def test_a_further_request_is_turned_away_while_one_waits():
    entered = []

    def second():
        with hold_slot():
            entered.append("second")

    thread = threading.Thread(target=second)
    with hold_slot():
        thread.start()
        _wait_until_one_is_waiting()
        with pytest.raises(UploadCoalesced), hold_slot():
            entered.append("third")
    thread.join(10)

    assert entered == ["second"]


def test_the_time_limit_ends_a_wait_and_frees_the_waiting_place():
    with hold_slot():
        with pytest.raises(UploadTimedOut), upload_slot(1):
            pass
        assert not lock_is_held(WAITING)
        assert lock_is_held(RUNNING)
    assert not lock_is_held(RUNNING)


def test_the_time_limit_interrupts_a_blocked_call_and_restores_the_signal_handler():
    before = signal.getsignal(signal.SIGALRM)

    with pytest.raises(UploadTimedOut), time_limit(1):
        threading.Event().wait(10)

    assert signal.getsignal(signal.SIGALRM) is before
