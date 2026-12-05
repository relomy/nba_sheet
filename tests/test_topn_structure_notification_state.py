from __future__ import annotations

import errno
import json
from datetime import datetime, timezone

import pytest

from nba_sheet import config as app_config
from nba_sheet.paths import repo_file
from nba_sheet.services import file_handler
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.types import TopNStructureNotificationState, TopNStructureSnapshot


def _snapshot() -> TopNStructureSnapshot:
    return {
        "requested_count": 5,
        "found_count": 4,
        "min_lineup_diff": 2,
        "must_have_min_appearances": 3,
        "core_locks": ["Alpha"],
        "must_haves": ["Beta"],
        "strong_pool": ["Gamma"],
        "exposures": [
            {
                "name": "Alpha",
                "team": "A",
                "position": "PG",
                "appearances": 4,
                "exposure_pct": 100.0,
                "avg_points": 35.5,
            }
        ],
    }


def _state() -> TopNStructureNotificationState:
    alert_sent_at = datetime(2026, 3, 30, 9, 15, tzinfo=timezone.utc)
    started_at = datetime(2026, 3, 30, 9, 10, tzinfo=timezone.utc)
    cooldown_until = datetime(2026, 3, 30, 10, 15, tzinfo=timezone.utc)
    return {
        "last_sent_topn_snapshot": _snapshot(),
        "last_topn_alert_sent_at": alert_sent_at,
        "pending_stabilization": {
            "snapshot": _snapshot(),
            "started_at": started_at,
            "fingerprint": "fp-1",
            "run_count": 2,
        },
        "deferred_cooldown": {
            "snapshot": _snapshot(),
            "until": cooldown_until,
        },
    }


def test_topn_notification_state_path_defaults(monkeypatch) -> None:
    monkeypatch.delenv("NBA_SHEET_TOPN_NOTIFICATION_STATE_FILE", raising=False)

    assert app_config.topn_notification_state_path() == repo_file("topn_notification_state.json")


def test_topn_notification_state_path_uses_env_override(monkeypatch) -> None:
    monkeypatch.setenv("NBA_SHEET_TOPN_NOTIFICATION_STATE_FILE", "state/topn_state.json")

    assert app_config.topn_notification_state_path() == repo_file("state/topn_state.json")


@pytest.mark.parametrize("contents", ["", "{", "not-json"])
def test_load_defaults_for_missing_or_invalid_state_file(tmp_path, contents: str) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    path.write_text(contents, encoding="utf-8")

    assert store.load() == topn_state.default_notification_state()


def test_load_defaults_when_state_file_is_missing(tmp_path) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)

    assert not path.exists()
    assert store.load() == topn_state.default_notification_state()


def test_save_and_load_round_trip(tmp_path) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    state = _state()

    store.save(state)

    assert store.load() == state


def test_save_writes_iso_datetimes_as_indented_json_creating_the_parent_directory(tmp_path) -> None:
    path = tmp_path / "state" / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)

    store.save(_state())

    expected = {
        "last_sent_topn_snapshot": _snapshot(),
        "last_topn_alert_sent_at": "2026-03-30T09:15:00+00:00",
        "pending_stabilization": {
            "snapshot": _snapshot(),
            "started_at": "2026-03-30T09:10:00+00:00",
            "fingerprint": "fp-1",
            "run_count": 2,
        },
        "deferred_cooldown": {"snapshot": _snapshot(), "until": "2026-03-30T10:15:00+00:00"},
    }
    assert path.read_text(encoding="utf-8") == json.dumps(expected, indent=4)


def test_failed_save_preserves_previous_state_and_removes_temporary_file(tmp_path, monkeypatch) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    previous_state = _state()
    next_state = _state()
    next_state["last_topn_alert_sent_at"] = datetime(2026, 3, 30, 11, 15, tzinfo=timezone.utc)
    store.save(previous_state)

    def fail_fsync(_file_descriptor: int) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(file_handler.os, "fsync", fail_fsync)

    with pytest.raises(OSError, match="No space left on device"):
        store.save(next_state)

    assert store.load() == previous_state
    assert not path.with_name(path.name + ".tmp").exists()


def test_load_normalizes_missing_keys(tmp_path) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    path.write_text(
        json.dumps(
            {
                "last_sent_topn_snapshot": {
                    "requested_count": 5,
                    "core_locks": ["Alpha"],
                },
                "pending_stabilization": {
                    "started_at": "2026-03-30T09:10:00+00:00",
                },
            }
        ),
        encoding="utf-8",
    )

    state = store.load()

    assert state["last_sent_topn_snapshot"]["requested_count"] == 5
    assert state["last_sent_topn_snapshot"]["found_count"] == 0
    assert state["last_sent_topn_snapshot"]["min_lineup_diff"] == 0
    assert state["last_sent_topn_snapshot"]["must_have_min_appearances"] == 0
    assert state["last_sent_topn_snapshot"]["core_locks"] == ["Alpha"]
    assert state["last_sent_topn_snapshot"]["must_haves"] == []
    assert state["last_sent_topn_snapshot"]["strong_pool"] == []
    assert state["last_sent_topn_snapshot"]["exposures"] == []
    assert "ranked_lineups" not in state["last_sent_topn_snapshot"]
    assert "warning" not in state["last_sent_topn_snapshot"]
    assert state["last_topn_alert_sent_at"] is None
    assert state["pending_stabilization"]["started_at"] == datetime(2026, 3, 30, 9, 10, tzinfo=timezone.utc)
    assert state["pending_stabilization"]["snapshot"] is None
    assert state["pending_stabilization"]["fingerprint"] is None
    assert state["pending_stabilization"]["run_count"] == 0
    assert state["deferred_cooldown"] == topn_state.default_cooldown_state()


def test_load_preserves_stabilization_identity_fields(tmp_path) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    path.write_text(
        json.dumps(
            {
                "last_sent_topn_snapshot": _snapshot(),
                "last_topn_alert_sent_at": "2026-03-30T09:15:00+00:00",
                "pending_stabilization": {
                    "snapshot": _snapshot(),
                    "started_at": "2026-03-30T09:10:00+00:00",
                    "fingerprint": "fp-2",
                    "run_count": 3,
                },
                "deferred_cooldown": {
                    "snapshot": _snapshot(),
                    "until": "2026-03-30T10:15:00+00:00",
                },
            }
        ),
        encoding="utf-8",
    )

    state = store.load()

    assert state["pending_stabilization"]["fingerprint"] == "fp-2"
    assert state["pending_stabilization"]["run_count"] == 3


def test_load_drops_malformed_nested_list_entries(tmp_path) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    path.write_text(
        json.dumps(
            {
                "last_sent_topn_snapshot": {
                    "requested_count": 5,
                    "found_count": 1,
                    "min_lineup_diff": 2,
                    "must_have_min_appearances": 3,
                    "core_locks": ["Alpha", None, 7],
                    "must_haves": ["Beta", None],
                    "strong_pool": ["Gamma", None],
                    "exposures": [
                        None,
                        {
                            "name": "Alpha",
                            "team": "A",
                            "position": "PG",
                            "appearances": 4,
                            "exposure_pct": 100.0,
                            "avg_points": 35.5,
                        },
                        "bad",
                    ],
                    "warning": None,
                },
                "pending_stabilization": {
                    "snapshot": [None, "bad"],
                    "started_at": "2026-03-30T09:10:00+00:00",
                },
                "deferred_cooldown": {
                    "snapshot": [None, "bad"],
                    "until": "2026-03-30T10:15:00+00:00",
                },
            }
        ),
        encoding="utf-8",
    )

    state = store.load()

    assert state["last_sent_topn_snapshot"]["core_locks"] == ["Alpha", "7"]
    assert state["last_sent_topn_snapshot"]["must_haves"] == ["Beta"]
    assert state["last_sent_topn_snapshot"]["strong_pool"] == ["Gamma"]
    assert len(state["last_sent_topn_snapshot"]["exposures"]) == 1
    assert state["last_sent_topn_snapshot"]["exposures"][0]["name"] == "Alpha"
    assert "ranked_lineups" not in state["last_sent_topn_snapshot"]
    assert "warning" not in state["last_sent_topn_snapshot"]
    assert state["pending_stabilization"]["snapshot"] is None
    assert state["deferred_cooldown"]["snapshot"] is None


def test_load_drops_ranked_lineups_from_snapshot_state(tmp_path) -> None:
    path = tmp_path / "topn_notification_state.json"
    store = topn_state.JsonFileTopNNotificationStateStore(path)
    path.write_text(
        json.dumps(
            {
                "last_sent_topn_snapshot": {
                    "requested_count": 5,
                    "found_count": 5,
                    "min_lineup_diff": 2,
                    "must_have_min_appearances": 3,
                    "core_locks": ["Alpha"],
                    "must_haves": ["Beta"],
                    "strong_pool": ["Gamma"],
                    "exposures": [],
                    "ranked_lineups": [
                        {
                            "Lineup": [
                                {"Name": "Alpha"},
                            ]
                        }
                    ],
                    "warning": "unused",
                }
            }
        ),
        encoding="utf-8",
    )

    state = store.load()

    assert "ranked_lineups" not in state["last_sent_topn_snapshot"]
    assert "warning" not in state["last_sent_topn_snapshot"]
