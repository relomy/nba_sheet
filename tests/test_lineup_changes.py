import copy
from datetime import datetime, timezone

from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.lineup_comparison_identity import (
    canonical_lineup_key,
    lineups_effectively_same,
    lineups_have_same_players,
)
from nba_sheet.services.lineup_handler import compare_lineups
from nba_sheet.services.types import OptimalLineups
from tests.typed_fixtures import lineup_change

mock_old_lineups: OptimalLineups = {
    "ETR DK Points": {
        "Lineup": [
            {
                "Name": "Luka Doncic",
                "Position": "PG",
                "Team": "Dallas Mavericks",
                "Salary": 9800,
                "ETR DK Points": 45.0,
                "Minutes": 36.0,
            },
            {
                "Name": "Devin Booker",
                "Position": "SG",
                "Team": "Phoenix Suns",
                "Salary": 7600,
                "ETR DK Points": 32.5,
                "Minutes": 34.0,
            },
            {
                "Name": "Jayson Tatum",
                "Position": "SF",
                "Team": "Boston Celtics",
                "Salary": 7100,
                "ETR DK Points": 28.0,
                "Minutes": 33.5,
            },
            {
                "Name": "Kevin Durant",
                "Position": "PF",
                "Team": "Phoenix Suns",
                "Salary": 6900,
                "ETR DK Points": 26.5,
                "Minutes": 32.0,
            },
            {
                "Name": "Nikola Jokic",
                "Position": "C",
                "Team": "Denver Nuggets",
                "Salary": 7200,
                "ETR DK Points": 30.5,
                "Minutes": 33.0,
            },
            {
                "Name": "Jalen Brunson",
                "Position": "G",
                "Team": "New York Knicks",
                "Salary": 5200,
                "ETR DK Points": 24.0,
                "Minutes": 28.5,
            },
            {
                "Name": "Kawhi Leonard",
                "Position": "F",
                "Team": "LA Clippers",
                "Salary": 5400,
                "ETR DK Points": 23.0,
                "Minutes": 29.0,
            },
            {
                "Name": "Anthony Davis",
                "Position": "UTIL",
                "Team": "Los Angeles Lakers",
                "Salary": 4800,
                "ETR DK Points": 21.5,
                "Minutes": 27.5,
            },
        ],
        "Total Salary": 54000,
        "Total ETR DK Points": 231.0,
    },
    "FL DK Points": {
        "Lineup": [
            {
                "Name": "Player D",
                "Position": "PF",
                "Team": "Phoenix Suns",
                "Salary": 7000,
                "FL DK Points": 25.0,
                "Minutes": 30.0,
            },
            {
                "Name": "Player H",
                "Position": "C",
                "Team": "LA Clippers",
                "Salary": 6400,
                "FL DK Points": 24.5,
                "Minutes": 32.0,
            },
        ],
        "Total Salary": 13400,
        "Total FL DK Points": 49.5,
    },
    "Averaged DK Points": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Denver Nuggets",
                "Salary": 8000,
                "Averaged DK Points": 45.0,
                "Minutes": 33.0,
            }
        ],
        "Total Salary": 8000,
        "Total Averaged DK Points": 45.0,
    },
}

mock_new_lineups: OptimalLineups = {
    "ETR DK Points": {
        "Lineup": [
            {
                "Name": "Shai Gilgeous-Alexander",
                "Position": "PG",
                "Team": "Oklahoma City Thunder",
                "Salary": 10200,
                "ETR DK Points": 47.5,
                "Minutes": 37.0,
                "Tipoff (ET)": "2026-02-08 19:30",
            },
            {
                "Name": "Tyrese Haliburton",
                "Position": "SG",
                "Team": "Indiana Pacers",
                "Salary": 7400,
                "ETR DK Points": 30.0,
                "Minutes": 33.0,
                "Tipoff (ET)": "2026-02-08 19:30",
            },
            {
                "Name": "LeBron James",
                "Position": "SF",
                "Team": "Los Angeles Lakers",
                "Salary": 6800,
                "ETR DK Points": 27.0,
                "Minutes": 32.0,
                "Tipoff (ET)": "2026-02-08 22:00",
            },
            {
                "Name": "Giannis Antetokounmpo",
                "Position": "PF",
                "Team": "Milwaukee Bucks",
                "Salary": 6700,
                "ETR DK Points": 25.5,
                "Minutes": 31.0,
                "Tipoff (ET)": "2026-02-08 20:00",
            },
            {
                "Name": "Joel Embiid",
                "Position": "C",
                "Team": "Philadelphia 76ers",
                "Salary": 7500,
                "ETR DK Points": 31.0,
                "Minutes": 34.0,
                "Tipoff (ET)": "2026-02-08 19:00",
            },
            {
                "Name": "Kevin Porter Jr",
                "Position": "G",
                "Team": "Houston Rockets",
                "Salary": 5200,
                "ETR DK Points": 26.2,
                "Minutes": 28.0,
                "Tipoff (ET)": "2026-02-08 20:30",
            },
            {
                "Name": "Jimmy Butler",
                "Position": "F",
                "Team": "Miami Heat",
                "Salary": 5600,
                "ETR DK Points": 24.0,
                "Minutes": 29.5,
                "Tipoff (ET)": "2026-02-08 20:30",
            },
            {
                "Name": "Bam Adebayo",
                "Position": "UTIL",
                "Team": "Miami Heat",
                "Salary": 4900,
                "ETR DK Points": 22.0,
                "Minutes": 28.0,
                "Tipoff (ET)": "2026-02-08 20:30",
            },
        ],
        "Total Salary": 54200,
        "Total ETR DK Points": 229.5,
    },
    "FL DK Points": {
        "Lineup": [
            {
                "Name": "Player D",
                "Position": "PF",
                "Team": "Phoenix Suns",
                "Salary": 7000,
                "FL DK Points": 25.0,
                "Minutes": 30.0,
            },
            {
                "Name": "Player H",
                "Position": "C",
                "Team": "LA Clippers",
                "Salary": 6400,
                "FL DK Points": 23.0,  # ↓
                "Minutes": 30.0,  # ↓
            },
        ],
        "Total Salary": 13400,
        "Total FL DK Points": 48.0,
    },
    "Averaged DK Points": {
        "Lineup": [
            {
                "Name": "Player E",
                "Position": "SF",
                "Team": "Denver Nuggets",
                "Salary": 8000,
                "Averaged DK Points": 50.0,  # ↑
                "Minutes": 38.0,  # ↑
            }
        ],
        "Total Salary": 8000,
        "Total Averaged DK Points": 50.0,
    },
}


def test_compact_change_notifications_output() -> None:
    new_lineups = copy.deepcopy(mock_new_lineups)
    new_lineups["ETR DK Points"]["Lineup"][1]["Name"] = "Damian Lillard"

    changes = compare_lineups(mock_old_lineups, new_lineups)
    etr_changes = [c for c in changes if c["metric"] == "ETR DK Points"]

    notifications = generate_compact_change_notifications(
        etr_changes,
        required_players=["Michael Jordan", "Bam Adebayo"],
        ignored_players=["Bam Adebayo", "Unlisted Player"],
    )
    assert notifications == [
        "🚨 **ETR Opto** · 8 swaps ↗ 233.2 (+2.2)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a\n"
        "Note: ignored overrides required for Adebayo.\n"
        "```diff\n"
        "  POS PLAYER        TM  TIP   SAL  PTS\n"
        "+ PG  Gilgeous-Al…  OKC 730  10.2 47.5\n"
        "+ SG  Lillard       IND 730   7.4 30.0\n"
        "+ SF  James         LAL 1000  6.8 27.0\n"
        "+ PF  Antetokounm…  MIL 800   6.7 25.5\n"
        "+ C   Embiid        PHI 700   7.5 31.0\n"
        "+ G   Porter        HOU 830   5.2 26.2\n"
        "+ F   Butler        MIA 830   5.6 24.0\n"
        "+ UT  Adebayo       MIA 830   4.9 22.0\n"
        "- out Doncic·Booker·Tatum·Durant\n"
        "- out Jokic·Brunson·Leonard·Davis\n"
        "```\n"
        "───\n```diff\n+ IN  Gilgeous-Alexander · Lillard\n+ IN  James · Antetokounmpo · Embiid\n+ IN  Porter · Butler · Adebayo\n- OUT Doncic · Booker · Tatum · Durant\n- OUT Jokic · Brunson · Leonard\n- OUT Davis\n```\n"
        "Required players:\n"
        "```text\n"
        "Jordan\n"
        "```\n"
        "Ignored players:\n"
        "```text\n"
        "Adebayo  MIA\n"
        "Player\n"
        "```"
    ]


def test_compact_notifications_same_as_etr_note() -> None:
    etr_lineup = [
        {"Name": "Player A", "Position": "PG", "Salary": 5000},
        {"Name": "Player B", "Position": "SG", "Salary": 6000},
    ]
    averaged_lineup = [
        {"Name": "Player B", "Position": "G", "Salary": 6000},
        {"Name": "Player A", "Position": "UTIL", "Salary": 5000},
    ]

    assert lineups_effectively_same(etr_lineup, averaged_lineup)
    assert canonical_lineup_key(etr_lineup) == canonical_lineup_key(averaged_lineup)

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
            },
            {
                "Name": "Player B",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 28.0,
                "Minutes": 30.0,
            },
        ],
        "old_lineup": [],
        "same_as_etr": True,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        required_players=["Player A"],
        ignored_players=["Player A", "Other Name"],
    )[0]
    assert "Note: ETR/FL averaged lineup is the same as ETR (players + salary)." in message
    assert "```diff" not in message
    assert "Required players:" not in message
    assert "Ignored players:" not in message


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


def test_compact_notifications_snapshot_same_as_etr() -> None:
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
        etr_last_updated=datetime(2026, 2, 8, 11, 58, tzinfo=timezone.utc),
        flabs_last_updated=datetime(2026, 2, 8, 11, 40, tzinfo=timezone.utc),
        now=now,
    )[0]
    expected = (
        "**ETR/FL Averaged Opto** 30.0\n"
        "-# ETR 2m · FL 20m\n"
        "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."
    )
    assert message == expected


def test_compact_notifications_snapshot_moves_and_changes() -> None:
    now = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)
    change = {
        "metric": "ETR DK Points",
        "added": [
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
            }
        ],
        "removed": [
            {
                "Name": "Old Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 20.0,
                "Minutes": 28.0,
            }
        ],
        "new_lineup": [
            {
                "Name": "Zach LaVine",
                "Position": "SG",
                "Salary": 8000,
                "ETR DK Points": 40.0,
                "Minutes": 34.0,
                "Tipoff (ET)": "2026-02-08 20:00",
            },
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
                "Tipoff (ET)": "2026-02-08 19:30",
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

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        etr_last_updated=datetime(2026, 2, 8, 11, 58, tzinfo=timezone.utc),
        flabs_last_updated=datetime(2026, 2, 8, 11, 40, tzinfo=timezone.utc),
        now=now,
    )[0]
    expected = (
        "🚨 **ETR Opto** · 1 swap · 1 move ↗ 65.0 (+5.0)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR 2m · FL 20m\n"
        "```diff\n"
        "  POS PLAYER    TM TIP SAL  PTS\n"
        "+ PG  N.Player     730 5.0 25.0\n"
        "- PG  O.Player     ?   5.0 20.0\n"
        "  SG  LaVine       800 8.0 40.0 ↻G\n"
        "```"
        "\n───\n```diff\n+ IN  N.Player\n- OUT O.Player\n\n↻ MOVE LaVine G → SG\n```"
    )
    assert message == expected


def test_compact_notifications_snapshot_conflict_note() -> None:
    now = datetime(2026, 2, 8, 12, 0, tzinfo=timezone.utc)
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {
                "Name": "Player A",
                "Position": "PG",
                "Team": "LAL",
                "Salary": 5000,
                "ETR DK Points": 30.0,
                "Minutes": 32.0,
                "Tipoff (ET)": "2026-02-08 20:00",
            }
        ],
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        required_players=["Player A", "Player B"],
        ignored_players=["Player A", "Player B", "Player C"],
        etr_last_updated=datetime(2026, 2, 8, 11, 58, tzinfo=timezone.utc),
        flabs_last_updated=datetime(2026, 2, 8, 11, 40, tzinfo=timezone.utc),
        now=now,
    )[0]
    expected = (
        "**ETR Opto** 30.0\n"
        "-# ETR 2m · FL 20m\n"
        "Note: ignored overrides required for A, B.\n"
        "```diff\n"
        "  POS PLAYER  TM  TIP SAL  PTS\n"
        "  PG  A       LAL 800 5.0 30.0\n"
        "```\n"
        "Ignored players:\n"
        "```text\n"
        "A  LAL\n"
        "B\n"
        "C\n"
        "```"
    )
    assert message == expected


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

    message = generate_compact_change_notifications([lineup_change(change)])[0]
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

    message = generate_compact_change_notifications([lineup_change(change)])[0]
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER    TM SAL  PTS\n+ PG  N.Player     5.0 25.0\n- PG  O.Player     5.0 20.0\n  SG  LaVine       8.0 40.0 ↻G\n```"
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

    message = generate_compact_change_notifications([lineup_change(change)])[0]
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

    message = generate_compact_change_notifications([lineup_change(change)])[0]
    assert "↻" not in message


def test_compact_notifications_different_from_etr() -> None:
    etr_lineup = [
        {"Name": "Player A", "Position": "PG", "Salary": 5000},
        {"Name": "Player B", "Position": "SG", "Salary": 6000},
    ]
    averaged_lineup = [
        {"Name": "Player A", "Position": "PG", "Salary": 5100},
        {"Name": "Player C", "Position": "SG", "Salary": 6000},
    ]

    assert not lineups_effectively_same(etr_lineup, averaged_lineup)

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

    message = generate_compact_change_notifications([lineup_change(change)])[0]
    assert "Note: ETR/FL averaged lineup is the same as ETR (players + salary)." not in message
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER  TM SAL  PTS\n  PG  A          5.1 31.0\n+ SG  C          6.0 27.0\n- SG  B          6.0 28.0\n```"
    )


def test_averaged_notification_same_as_etr_message() -> None:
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
            },
            {
                "Name": "Player B",
                "Position": "SG",
                "Salary": 6000,
                "Averaged DK Points": 28.0,
                "Minutes": 30.0,
            },
        ],
        "old_lineup": [],
        "same_as_etr": True,
    }

    message = generate_compact_change_notifications([lineup_change(change)])[0]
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

    message = generate_compact_change_notifications([lineup_change(change)])[0]
    assert "ETR/FL averaged lineup is the same as ETR" not in message
    assert message.split("\n", 2)[2].split("\n───", 1)[0] == (
        "```diff\n  POS PLAYER  TM SAL  PTS\n  PG  A          5.0 31.0\n+ SG  C          6.0 27.0\n- SG  B          6.0 28.0\n```"
    )


def test_same_players_empty_vs_empty_is_same() -> None:
    assert lineups_have_same_players([], []) is True


def test_compact_notifications_use_one_display_name_mapping_for_required_and_ignored_players() -> None:
    change = {
        "metric": "ETR DK Points",
        "added": [],
        "removed": [],
        "new_lineup": [
            {"Name": "Kenrich Williams", "Position": "PG", "Salary": 5000, "ETR DK Points": 30.0, "Minutes": 32.0},
        ],
        "old_lineup": [],
        "same_as_etr": False,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        required_players=["Kenrich Williams"],
        ignored_players=["Patrick Williams"],
    )[0]

    assert "Required players:\n```text\nK.Williams\n```" in message
    assert "Ignored players:\n```text\nP.Williams\n```" in message
