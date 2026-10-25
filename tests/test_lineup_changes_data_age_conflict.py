from datetime import datetime, timezone

from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from tests.typed_fixtures import lineup_change


def test_compact_notifications_include_inline_data_age() -> None:
    now = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
            }
        ],
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        etr_last_updated=datetime(2026, 2, 8, 11, 58, tzinfo=timezone.utc),
        flabs_last_updated=datetime(2026, 2, 8, 11, 40, tzinfo=timezone.utc),
        now=now,
    )[0]
    assert message.startswith("**ETR Opto** 30.0\n-# ETR 2m · FL 20m\n")


def test_compact_notifications_data_age_uses_na_for_missing() -> None:
    now = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)
    change = {
        "metric": "Averaged DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "Averaged DK Points": 30.0,
                "Minutes": 32.0,
            }
        ],
        "old_lineup": [],
        "same_as_etr": True,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        etr_last_updated=None,
        flabs_last_updated=datetime(2026, 2, 8, 11, 53, tzinfo=timezone.utc),
        now=now,
    )[0]
    assert message.startswith("**ETR/FL Averaged Opto** 30.0\n-# ETR n/a · FL 7m\n")


def test_compact_notifications_data_age_renders_fl_disabled() -> None:
    now = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
            }
        ],
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        etr_last_updated=datetime(2026, 2, 8, 11, 58, tzinfo=timezone.utc),
        flabs_last_updated=None,
        flabs_status="disabled",
        now=now,
    )[0]
    assert "\n-# ETR 2m\n" in message
    assert "FL disabled" not in message
    assert "| FL" not in message


def test_compact_notifications_data_age_uses_na_for_non_disabled_missing_flabs() -> None:
    now = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
            }
        ],
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        etr_last_updated=datetime(2026, 2, 8, 11, 58, tzinfo=timezone.utc),
        flabs_last_updated=None,
        flabs_status="unavailable",
        now=now,
    )[0]
    assert "\n-# ETR 2m · FL n/a\n" in message


def test_compact_notifications_conflict_note_lists_overlaps() -> None:
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
            }
        ],
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        required_players=["Player A", "Player B"],
        ignored_players=["Player A", "Player B", "Player C"],
    )[0]
    assert "Note: ignored overrides required for A, B." in message
