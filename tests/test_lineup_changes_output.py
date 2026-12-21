import copy

from nba_sheet.services import notification_delivery
from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.opto_comparison import (
    canonical_lineup_key,
    compare_optos,
    same_players_and_salaries,
)
from nba_sheet.services.types import LineupEntry, OptimalLineups
from tests.clock_lock import FIXED_NOW
from tests.lineup_changes_helpers import ETR_UPDATED, FLABS_UPDATED, NOW
from tests.lineup_notification_helpers import player_constraints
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
        "Total ETR DK Points": 233.2,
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

    etr = "ETR DK Points"
    comparison = compare_optos(etr, mock_old_lineups[etr], new_lineups[etr])

    notifications = generate_compact_change_notifications(
        [notification_delivery.lineup_change(etr, comparison)],
        **player_constraints(["Michael Jordan", "Bam Adebayo"], ["Bam Adebayo", "Unlisted Player"]),
        now=FIXED_NOW,
    )
    assert notifications == [
        (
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
            "\n"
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
        )
    ]


def test_compact_notifications_same_as_etr_note() -> None:
    etr_lineup: list[LineupEntry] = [
        {"Name": "Player A", "Position": "PG", "Salary": 5000},
        {"Name": "Player B", "Position": "SG", "Salary": 6000},
    ]
    averaged_lineup: list[LineupEntry] = [
        {"Name": "Player B", "Position": "G", "Salary": 6000},
        {"Name": "Player A", "Position": "UTIL", "Salary": 5000},
    ]

    assert same_players_and_salaries(etr_lineup, averaged_lineup)
    assert canonical_lineup_key(etr_lineup) == canonical_lineup_key(averaged_lineup)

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

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        **player_constraints(["Player A"], ["Player A", "Other Name"]),
        now=FIXED_NOW,
    )[0]
    assert "Note: ETR/FL averaged lineup is the same as ETR (players + salary)." in message
    assert "```diff" not in message
    assert "Required players:" not in message
    assert "Ignored players:" not in message


def test_compact_notifications_snapshot_same_as_etr() -> None:
    now = NOW
    new_lineup = [
        {
            "Name": "Player A",
            "Position": "PG",
            "Salary": 5000,
            "Averaged DK Points": 30.0,
            "Minutes": 32.0,
        }
    ]
    change = {
        "metric": "Averaged DK Points",
        "added": new_lineup,
        "removed": [],
        "new_lineup": new_lineup,
        "old_lineup": [],
        "same_as_etr": True,
    }

    message = generate_compact_change_notifications(
        [lineup_change(change)],
        etr_last_updated=ETR_UPDATED,
        flabs_last_updated=FLABS_UPDATED,
        now=now,
    )[0]
    expected = (
        "**ETR/FL Averaged Opto** 30.0\n"
        "-# ETR 2m · FL 20m\n"
        "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."
    )
    assert message == expected


def test_compact_notifications_snapshot_moves_and_changes() -> None:
    now = NOW
    change = {
        "metric": "ETR DK Points",
        "added": [
            {
                "Name": "New Player",
                "Position": "PG",
                "Salary": 5000,
                "ETR DK Points": 25.0,
                "Minutes": 30.0,
                "Tipoff (ET)": "2026-02-08 19:30",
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
        etr_last_updated=ETR_UPDATED,
        flabs_last_updated=FLABS_UPDATED,
        now=now,
    )[0]
    expected = (
        "🚨 **ETR Opto** · 1 swap · 1 move ↗ 65.0 (+5.0)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR 2m · FL 20m\n"
        "```diff\n"
        "  POS PLAYER    TM TIP SAL  PTS\n"
        "+ PG  N.Player     730 5.0 25.0\n"
        "  SG  LaVine       800 8.0 40.0 ↻G\n"
        "\n"
        "- PG  O.Player     ?   5.0 20.0\n"
        "```"
        "\n───\n```diff\n+ IN  N.Player\n- OUT O.Player\n\n↻ MOVE LaVine G → SG\n```"
    )
    assert message == expected


def test_compact_notifications_snapshot_conflict_note() -> None:
    now = NOW
    new_lineup = [
        {
            "Name": "Player A",
            "Position": "PG",
            "Team": "LAL",
            "Salary": 5000,
            "ETR DK Points": 30.0,
            "Minutes": 32.0,
            "Tipoff (ET)": "2026-02-08 20:00",
        }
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
        **player_constraints(["Player A", "Player B"], ["Player A", "Player B", "Player C"]),
        etr_last_updated=ETR_UPDATED,
        flabs_last_updated=FLABS_UPDATED,
        now=now,
    )[0]
    expected = (
        "**ETR Opto** 30.0\n"
        "-# ETR 2m · FL 20m\n"
        "Note: ignored overrides required for A, B.\n"
        "```diff\n"
        "  POS PLAYER  TM  TIP SAL  PTS\n"
        "+ PG  A       LAL 800 5.0 30.0\n"
        "```\n"
        "Ignored players:\n"
        "```text\n"
        "A  LAL\n"
        "B\n"
        "C\n"
        "```"
    )
    assert message == expected
