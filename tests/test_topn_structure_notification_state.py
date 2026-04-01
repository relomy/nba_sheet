from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from nba_sheet import config as app_config
from nba_sheet.paths import repo_file
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.types import EtrTopNAnalysis, TopNStructureNotificationState


def _snapshot() -> EtrTopNAnalysis:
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
        "ranked_lineups": [
            {
                "Lineup": [
                    {
                        "Name": "Alpha",
                        "Position": "PG",
                        "Team": "A",
                        "Salary": 6000,
                        "Minutes": 34.0,
                        "Eligible": "PG",
                        "Game": "A@B",
                        "Tipoff (ET)": "2026-03-30 19:30",
                        "TipoffUtc": "2026-03-30T23:30:00+00:00",
                        "TipoffSortKey": "1774913400",
                        "DK Points": 35.5,
                        "ETR DK Points": 35.5,
                        "FL DK Points": 0.0,
                        "Averaged DK Points": 0.0,
                    }
                ],
                "Total Salary": 6000,
                "Total DK Points": 0.0,
                "Total ETR DK Points": 35.5,
                "Total FL DK Points": 0.0,
                "Total Averaged DK Points": 0.0,
            }
        ],
        "warning": None,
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
def test_load_defaults_for_missing_or_invalid_state_file(tmp_path, monkeypatch, contents: str) -> None:
    path = tmp_path / "topn_notification_state.json"
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", path)
    path.write_text(contents, encoding="utf-8")

    assert topn_state.load_notification_state() == topn_state.default_notification_state()


def test_load_defaults_when_state_file_is_missing(tmp_path, monkeypatch) -> None:
    path = tmp_path / "topn_notification_state.json"
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", path)

    assert not path.exists()
    assert topn_state.load_notification_state() == topn_state.default_notification_state()


def test_save_and_load_round_trip(tmp_path, monkeypatch) -> None:
    path = tmp_path / "topn_notification_state.json"
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", path)
    state = _state()

    topn_state.save_notification_state(state)

    assert topn_state.load_notification_state() == state


def test_load_normalizes_missing_keys(tmp_path, monkeypatch) -> None:
    path = tmp_path / "topn_notification_state.json"
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", path)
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

    state = topn_state.load_notification_state()

    assert state["last_sent_topn_snapshot"]["requested_count"] == 5
    assert state["last_sent_topn_snapshot"]["found_count"] == 0
    assert state["last_sent_topn_snapshot"]["min_lineup_diff"] == 0
    assert state["last_sent_topn_snapshot"]["must_have_min_appearances"] == 0
    assert state["last_sent_topn_snapshot"]["core_locks"] == ["Alpha"]
    assert state["last_sent_topn_snapshot"]["must_haves"] == []
    assert state["last_sent_topn_snapshot"]["strong_pool"] == []
    assert state["last_sent_topn_snapshot"]["exposures"] == []
    assert state["last_sent_topn_snapshot"]["ranked_lineups"] == []
    assert state["last_sent_topn_snapshot"]["warning"] is None
    assert state["last_topn_alert_sent_at"] is None
    assert state["pending_stabilization"]["started_at"] == datetime(2026, 3, 30, 9, 10, tzinfo=timezone.utc)
    assert state["pending_stabilization"]["snapshot"] is None
    assert state["pending_stabilization"]["fingerprint"] is None
    assert state["pending_stabilization"]["run_count"] == 0
    assert state["deferred_cooldown"] == topn_state.default_cooldown_state()


def test_load_preserves_stabilization_identity_fields(tmp_path, monkeypatch) -> None:
    path = tmp_path / "topn_notification_state.json"
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", path)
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

    state = topn_state.load_notification_state()

    assert state["pending_stabilization"]["fingerprint"] == "fp-2"
    assert state["pending_stabilization"]["run_count"] == 3


def test_load_drops_malformed_nested_list_entries(tmp_path, monkeypatch) -> None:
    path = tmp_path / "topn_notification_state.json"
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", path)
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
                    "ranked_lineups": [
                        None,
                        {
                            "Lineup": [
                                None,
                                {
                                    "Name": "Alpha",
                                    "Position": "PG",
                                    "Team": "A",
                                    "Salary": 6000,
                                    "Minutes": 34.0,
                                    "Eligible": "PG",
                                    "Game": "A@B",
                                    "Tipoff (ET)": "2026-03-30 19:30",
                                    "TipoffUtc": "2026-03-30T23:30:00+00:00",
                                    "TipoffSortKey": "1774913400",
                                    "DK Points": 35.5,
                                    "ETR DK Points": 35.5,
                                    "FL DK Points": 0.0,
                                    "Averaged DK Points": 0.0,
                                },
                                3,
                            ],
                            "Total Salary": 6000,
                            "Total DK Points": 0.0,
                            "Total ETR DK Points": 35.5,
                            "Total FL DK Points": 0.0,
                            "Total Averaged DK Points": 0.0,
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

    state = topn_state.load_notification_state()

    assert state["last_sent_topn_snapshot"]["core_locks"] == ["Alpha", "7"]
    assert state["last_sent_topn_snapshot"]["must_haves"] == ["Beta"]
    assert state["last_sent_topn_snapshot"]["strong_pool"] == ["Gamma"]
    assert len(state["last_sent_topn_snapshot"]["exposures"]) == 1
    assert state["last_sent_topn_snapshot"]["exposures"][0]["name"] == "Alpha"
    assert len(state["last_sent_topn_snapshot"]["ranked_lineups"]) == 1
    assert len(state["last_sent_topn_snapshot"]["ranked_lineups"][0]["Lineup"]) == 1
    assert state["last_sent_topn_snapshot"]["ranked_lineups"][0]["Lineup"][0]["Name"] == "Alpha"
    assert state["pending_stabilization"]["snapshot"] is None
    assert state["deferred_cooldown"]["snapshot"] is None
