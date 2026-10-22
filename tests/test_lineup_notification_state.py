import json

from nba_sheet.services import lineup_handler
from nba_sheet.services.types import NotificationStateByMetric


def test_load_state_normalizes_legacy_shape(temp_lineup_file) -> None:
    temp_lineup_file.write_text(
        json.dumps({"ETR DK Points": {"Lineup": [], "Total ETR DK Points": 0.0}}),
        encoding="utf-8",
    )

    state = lineup_handler.load_notification_state()

    metric_state = state["ETR DK Points"]
    assert metric_state["current_lineup"] == {"Lineup": [], "Total ETR DK Points": 0.0}
    assert metric_state["last_notified_lineup"] is None
    assert metric_state["last_notified_projections"] is None
    assert metric_state["pending_bootstrap_notification"] is False


def test_load_state_without_projection_snapshot_keeps_lineups_and_has_no_snapshot(temp_lineup_file) -> None:
    lineup = {"Lineup": [], "Total ETR DK Points": 0.0}
    temp_lineup_file.write_text(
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

    state = lineup_handler.load_notification_state()

    assert state == {
        "ETR DK Points": {
            "current_lineup": lineup,
            "last_notified_lineup": lineup,
            "last_notified_projections": None,
            "pending_bootstrap_notification": True,
        }
    }


def test_save_state_round_trips_canonical_shape(temp_lineup_file) -> None:
    state: NotificationStateByMetric = {
        "ETR DK Points": {
            "current_lineup": {"Lineup": [], "Total ETR DK Points": 0.0},
            "last_notified_lineup": {"Lineup": [], "Total ETR DK Points": 0.0},
            "last_notified_projections": {
                "Ace": {"points": 0.0, "minutes": 0.0},
                "Bee": {"points": 28.5, "minutes": 31.0},
            },
            "pending_bootstrap_notification": False,
        }
    }

    lineup_handler.save_notification_state(state)

    raw = json.loads(temp_lineup_file.read_text(encoding="utf-8"))
    assert raw == state
    assert lineup_handler.load_notification_state() == state


def test_process_lineups_writes_canonical_shape(temp_lineup_file) -> None:
    lineup_handler.process_lineups({"ETR DK Points": {"Lineup": [], "Total ETR DK Points": 0.0}})

    raw = json.loads(temp_lineup_file.read_text(encoding="utf-8"))
    assert "current_lineup" in raw["ETR DK Points"]
