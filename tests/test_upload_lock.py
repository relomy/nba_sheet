"""One upload holds the running lock and one waits; a further request is turned away; a wait ends at the time limit."""

import signal
import threading

import pytest

from nba_sheet.services import upload_lock
from nba_sheet.services.upload_lock import UploadCoalesced, UploadTimedOut, hold_slot, time_limit, upload_slot
from tests.snapshot_upload_helpers import (
    HUNG_TEST_SECONDS,
    expire_time_limit_now,
    lock_is_held,
    signal_running_wait,
    wait_for_second_upload,
)

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

RUNNING = "snapshot_upload.running.lock"
WAITING = "snapshot_upload.waiting.lock"


def test_a_second_slot_waits_for_the_first_and_frees_its_waiting_place_once_it_runs(monkeypatch):
    order = []

    def second():
        with hold_slot():
            order.append(f"waiting place held: {lock_is_held(WAITING)}")

    thread = threading.Thread(target=second)
    with hold_slot():
        second_is_waiting = signal_running_wait(monkeypatch, order)
        thread.start()
        wait_for_second_upload(second_is_waiting)
        order.append("first is done")
    thread.join(HUNG_TEST_SECONDS)

    assert order == ["first is done", "second is running", "waiting place held: False"]
    assert not lock_is_held(WAITING) and not lock_is_held(RUNNING)


def test_a_further_request_is_turned_away_while_one_waits(monkeypatch):
    entered = []

    def second():
        with hold_slot():
            entered.append("second")

    thread = threading.Thread(target=second)
    with hold_slot():
        second_is_waiting = signal_running_wait(monkeypatch, [])
        thread.start()
        wait_for_second_upload(second_is_waiting)
        with pytest.raises(UploadCoalesced), hold_slot():
            entered.append("third")
    thread.join(HUNG_TEST_SECONDS)

    assert entered == ["second"]


def test_the_time_limit_ends_a_wait_and_frees_the_waiting_place(monkeypatch):
    with hold_slot():
        acquire = upload_lock._acquire

        def acquire_as_the_limit_expires(name):
            expire_time_limit_now()
            return acquire(name)

        monkeypatch.setattr(upload_lock, "_acquire", acquire_as_the_limit_expires)
        with pytest.raises(UploadTimedOut), upload_slot(100):
            pass
        assert not lock_is_held(WAITING)
        assert lock_is_held(RUNNING)
    assert not lock_is_held(RUNNING)


def test_the_time_limit_interrupts_a_blocked_call_and_restores_the_signal_handler():
    before = signal.getsignal(signal.SIGALRM)

    with pytest.raises(UploadTimedOut), time_limit(100):
        expire_time_limit_now()
        threading.Event().wait(HUNG_TEST_SECONDS)

    assert signal.getsignal(signal.SIGALRM) is before


def test_an_alarm_that_fires_as_the_block_ends_neither_raises_nor_leaves_the_handler(monkeypatch):
    before = signal.getsignal(signal.SIGALRM)
    real_alarm = signal.alarm

    def alarm_that_fires_just_before_it_is_cancelled(seconds):
        if seconds == 0:
            signal.raise_signal(signal.SIGALRM)
        return real_alarm(seconds)

    monkeypatch.setattr(signal, "alarm", alarm_that_fires_just_before_it_is_cancelled)

    with time_limit(100):
        pass

    assert signal.getsignal(signal.SIGALRM) is before
