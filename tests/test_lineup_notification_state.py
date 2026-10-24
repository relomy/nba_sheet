import errno
import json

import pytest

from nba_sheet.services import file_handler
from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore
from nba_sheet.services.types import NotificationStateByMetric


def test_load_without_a_state_file_is_empty(tmp_path) -> None:
    store = JsonFileNotificationStateStore(tmp_path / "optimized_lineups.json")

    assert store.load() == {}


def test_load_state_normalizes_legacy_shape(tmp_path) -> None:
    state_file = tmp_path / "optimized_lineups.json"
    state_file.write_text(
        json.dumps({"ETR DK Points": {"Lineup": [], "Total ETR DK Points": 0.0}}),
        encoding="utf-8",
    )

    state = JsonFileNotificationStateStore(state_file).load()

    metric_state = state["ETR DK Points"]
    assert metric_state["current_lineup"] == {"Lineup": [], "Total ETR DK Points": 0.0}
    assert metric_state["last_notified_lineup"] is None
    assert metric_state["last_notified_projections"] is None
    assert metric_state["pending_bootstrap_notification"] is False


def test_load_state_without_projection_snapshot_keeps_lineups_and_has_no_snapshot(tmp_path) -> None:
    lineup = {"Lineup": [], "Total ETR DK Points": 0.0}
    state_file = tmp_path / "optimized_lineups.json"
    state_file.write_text(
        json.dumps(
            {
                "ETR DK Points": {
                    "current_lineup": lineup,
                    "last_notified_lineup": lineup,
                    "pending_bootstrap_notification": True,
                }
            }
        ),
        encoding="utf-8",
    )

    state = JsonFileNotificationStateStore(state_file).load()

    assert state == {
        "ETR DK Points": {
            "current_lineup": lineup,
            "last_notified_lineup": lineup,
            "last_notified_projections": None,
            "pending_bootstrap_notification": True,
            "undelivered": False,
            "undelivered_debug_note": None,
        }
    }


def test_save_state_round_trips_canonical_shape(tmp_path) -> None:
    state: NotificationStateByMetric = {
        "ETR DK Points": {
            "current_lineup": {"Lineup": [], "Total ETR DK Points": 0.0},
            "last_notified_lineup": {"Lineup": [], "Total ETR DK Points": 0.0},
            "last_notified_projections": {
                "Ace": {"points": 0.0, "minutes": 0.0},
                "Bee": {"points": 28.5, "minutes": 31.0},
            },
            "pending_bootstrap_notification": False,
            "undelivered": True,
            "undelivered_debug_note": "DEBUG: Sent despite delta threshold",
        }
    }

    state_file = tmp_path / "optimized_lineups.json"
    store = JsonFileNotificationStateStore(state_file)

    store.save(state)

    raw = json.loads(state_file.read_text(encoding="utf-8"))
    assert raw == state
    assert store.load() == state


def test_save_raises_when_the_state_file_cannot_be_written(tmp_path) -> None:
    store = JsonFileNotificationStateStore(tmp_path / "missing_directory" / "optimized_lineups.json")

    with pytest.raises(OSError):
        store.save({})


def test_save_failure_preserves_previous_state_and_removes_temporary_file(tmp_path, monkeypatch) -> None:
    state_file = tmp_path / "optimized_lineups.json"
    store = JsonFileNotificationStateStore(state_file)
    previous_state: NotificationStateByMetric = {
        "ETR DK Points": {
            "current_lineup": {"Lineup": [], "Total ETR DK Points": 12.0},
            "last_notified_lineup": None,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
            "undelivered": False,
            "undelivered_debug_note": None,
        }
    }
    store.save(previous_state)

    def fail_fsync(_file_descriptor: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(file_handler.os, "fsync", fail_fsync)

    with pytest.raises(OSError, match="No space left on device"):
        store.save({})

    assert store.load() == previous_state
    assert not state_file.with_name(state_file.name + ".tmp").exists()
