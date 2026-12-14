from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.opto_comparison import (
    same_player_names,
    same_players_and_salaries,
)
from nba_sheet.services.types import LineupEntry
from tests.clock_lock import FIXED_NOW
from tests.typed_fixtures import lineup_change


def test_compact_notifications_moves_only() -> None:
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Zach LaVine",
                "Position": "SG",
                "Salary": 8000,
                "ETR DK Points": 40.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Isaac Okoro",
                "Position": "SF",
                "Salary": 4500,
                "ETR DK Points": 18.0,
                "Minutes": 28.0,
            },
        ],
        "old_lineup": [
            {
                "Name": "Zach LaVine",
                "Position": "G",
                "Salary": 8000,
                "ETR DK Points": 40.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Isaac Okoro",
                "Position": "SG",
                "Salary": 4500,
                "ETR DK Points": 18.0,
                "Minutes": 28.0,
            },
        ],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER  TM SAL  PTS\n  SG  LaVine     8.0 40.0 ↻G\n  SF  Okoro      4.5 18.0 ↻SG\n```"
    )


def test_compact_notifications_moves_and_swaps() -> None:
    change = {
        "metric": "ETR DK Points",
        "added": [
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
            },
        ],
        "removed": [
            {
                "Name": "Old Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 20.0,
                "Minutes": 28.0,
            },
        ],
        "new_lineup": [
            {
                "Name": "Zach LaVine",
                "Position": "SG",
                "Salary": 8000,
                "ETR DK Points": 40.0,
                "Minutes": 34.0,
            },
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
            },
        ],
        "old_lineup": [
            {
                "Name": "Zach LaVine",
                "Position": "G",
                "Salary": 8000,
                "ETR DK Points": 40.0,
                "Minutes": 34.0,
            },
            {
                "Name": "Old Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 20.0,
                "Minutes": 28.0,
            },
        ],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER    TM SAL  PTS\n+ PG  N.Player     5.0 25.0\n  SG  LaVine       8.0 40.0 ↻G\n\n- PG  O.Player     5.0 20.0\n```"
    )


def test_compact_notifications_moves_util_included() -> None:
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "UTIL",
                "Salary": 6000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
            },
        ],
        "old_lineup": [
            {
                "Name": "Player A",
                "Position": "SG",
                "Salary": 6000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
            },
        ],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert (
        message.split("\n", 2)[2].split("\n───", 1)[0]
        == "```diff\n  POS PLAYER  TM SAL  PTS\n  UT  A          6.0 30.0 ↻SG\n```"
    )


def test_compact_notifications_no_moves() -> None:
    change = {
        "metric": "ETR DK Points",
        "added": [
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
            },
        ],
        "removed": [
            {
                "Name": "Old Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 20.0,
                "Minutes": 28.0,
            },
        ],
        "new_lineup": [
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
            },
        ],
        "old_lineup": [
            {
                "Name": "Old Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 20.0,
                "Minutes": 28.0,
            },
        ],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert "↻" not in message


def test_compact_notifications_different_from_etr() -> None:
    etr_lineup: list[LineupEntry] = [
        {"Name": "Player A", "Position": "PG", "Salary": 5000},
        {"Name": "Player B", "Position": "SG", "Salary": 6000},
    ]
    averaged_lineup: list[LineupEntry] = [
        {"Name": "Player A", "Position": "PG", "Salary": 5100},
        {"Name": "Player C", "Position": "SG", "Salary": 6000},
    ]

    assert not same_players_and_salaries(etr_lineup, averaged_lineup)

    change = {
        "metric": "Averaged DK Points",
        "added": [
            {
                "Name": "Player C",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 27.0,
                "Minutes": 29.0,
            }
        ],
        "removed": [
            {
                "Name": "Player B",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 28.0,
                "Minutes": 30.0,
            }
        ],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5100,
                "Averaged DK Points": 31.0,
                "Minutes": 33.0,
            },
            {
                "Name": "Player C",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 27.0,
                "Minutes": 29.0,
            },
        ],
        "old_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "Averaged DK Points": 31.0,
                "Minutes": 33.0,
            },
            {
                "Name": "Player B",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 28.0,
                "Minutes": 30.0,
            },
        ],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert "Note: ETR/FL averaged lineup is the same as ETR (players + salary)." not in message
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER  TM SAL  PTS\n  PG  A          5.1 31.0\n+ SG  C          6.0 27.0\n\n- SG  B          6.0 28.0\n```"
    )


def test_averaged_notification_same_as_etr_message() -> None:
    new_lineup = [
        {
            "Name": "Player A",
            "Position": "PG",
            "Salary": 5000,
            "Averaged DK Points": 30.0,
            "Minutes": 32.0,
        },
        {
            "Name": "Player B",
            "Position": "SG",
            "Salary": 6000,
            "Averaged DK Points": 28.0,
            "Minutes": 30.0,
        },
    ]
    change = {
        "metric": "Averaged DK Points",
        "added": new_lineup,
        "removed": [],
        "new_lineup": new_lineup,
        "old_lineup": [],
        "same_as_etr": True,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert "ETR/FL averaged lineup is the same as ETR" in message
    assert "```diff" not in message


def test_averaged_notification_differs_from_etr_message() -> None:
    change = {
        "metric": "Averaged DK Points",
        "added": [
            {
                "Name": "Player C",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 27.0,
                "Minutes": 29.0,
            }
        ],
        "removed": [
            {
                "Name": "Player B",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 28.0,
                "Minutes": 30.0,
            }
        ],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "Averaged DK Points": 31.0,
                "Minutes": 33.0,
            },
            {
                "Name": "Player C",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 27.0,
                "Minutes": 29.0,
            },
        ],
        "old_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Salary": 5000,
                "Averaged DK Points": 31.0,
                "Minutes": 33.0,
            },
            {
                "Name": "Player B",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 28.0,
                "Minutes": 30.0,
            },
        ],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert "ETR/FL averaged lineup is the same as ETR" not in message
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER  TM SAL  PTS\n  PG  A          5.0 31.0\n+ SG  C          6.0 27.0\n\n- SG  B          6.0 28.0\n```"
    )


def test_same_players_empty_vs_empty_is_same() -> None:
    assert same_player_names([], []) is True


def test_compact_notifications_use_one_display_name_mapping_for_required_and_ignored_players() -> None:
    new_lineup = [
        {"Name": "Kenrich Williams", "Position": "PG", "Salary": 5000, "ETR DK Points": 30.0, "Minutes": 32.0},
    ]
    change = {
        "metric": "ETR DK Points",
        "added": new_lineup,
        "removed": [],
        "new_lineup": new_lineup,
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        required_players=["Kenrich Williams"],
        ignored_players=["Patrick Williams"],
        now=FIXED_NOW,
    )[0]

    assert "Required players:\n```text\nK.Williams\n```" in message
    assert "Ignored players:\n```text\nP.Williams\n```" in message
