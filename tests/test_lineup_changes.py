import copy
from datetime import datetime, timezone

from nba_sheet.services.lineup_comparison_handler import (
    canonical_lineup_key,
    generate_change_summary,
    generate_compact_change_notifications,
    lineups_effectively_same,
)
from nba_sheet.services.lineup_handler import process_lineups
from nba_sheet.services.player_deltas_service import (
    save_projection_data,
    update_and_get_player_deltas,
)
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


def test_lineup_changes_generate_notification(temp_lineup_file, temp_metric_cache) -> None:
    process_lineups(mock_old_lineups)

    new_lineups = copy.deepcopy(mock_new_lineups)
    new_lineups["ETR DK Points"]["Lineup"][1]["Name"] = "Damian Lillard"

    delta_metric_map = {
        "ETR DK Points": "DK Points",
        "FL DK Points": "DK Points",
        "Averaged DK Points": "DK Points",
    }
    for metric in new_lineups:
        players = new_lineups[metric]["Lineup"]
        delta_metric = delta_metric_map[metric]
        deltas = update_and_get_player_deltas(players, delta_metric)

        for player in players:
            delta_info = deltas.get(player["Name"])
            if delta_info:
                player["delta_points"] = delta_info.points
                player["delta_minutes"] = delta_info.minutes
            else:
                player["delta_points"] = ""
                player["delta_minutes"] = ""
            if delta_metric in player:
                player[metric] = player.pop(delta_metric)
        if "Total " + delta_metric in new_lineups[metric]:
            new_lineups[metric]["Total " + metric] = new_lineups[metric].pop("Total " + delta_metric)

    changes = process_lineups(new_lineups)

    assert changes
    notification = generate_change_summary(changes)
    assert "Opto changed" in notification


def test_compact_change_notifications_output(temp_lineup_file, temp_metric_cache) -> None:
    process_lineups(mock_old_lineups)

    new_lineups = copy.deepcopy(mock_new_lineups)
    new_lineups["ETR DK Points"]["Lineup"][1]["Name"] = "Damian Lillard"

    changes = process_lineups(new_lineups)
    etr_changes = [c for c in changes if c["metric"] == "ETR DK Points"]

    save_projection_data(
        "ETR DK Points",
        {
            "Michael Jordan": {"ETR DK Points": 46.0, "Minutes": 36.0},
            "Damian Lillard": {"ETR DK Points": 31.0, "Minutes": 32.0},
            "LeBron James": {"ETR DK Points": 26.0, "Minutes": 31.0},
            "Giannis Antetokounmpo": {"ETR DK Points": 26.5, "Minutes": 30.0},
            "Joel Embiid": {"ETR DK Points": 29.5, "Minutes": 33.0},
            "Kevin Porter Jr": {"ETR DK Points": 24.0, "Minutes": 27.0},
            "Jimmy Butler": {"ETR DK Points": 22.0, "Minutes": 28.0},
            "Bam Adebayo": {"ETR DK Points": 21.0, "Minutes": 27.0},
        },
    )

    notifications = generate_compact_change_notifications(
        etr_changes,
        required_players=["Michael Jordan", "Bam Adebayo"],
        ignored_players=["Bam Adebayo", "Unlisted Player"],
    )
    assert len(notifications) == 1
    message = notifications[0]
    assert "🚨 ETR Opto changed" in message
    assert "Changes:" in message
    assert "L. James" in message
    assert "K. Porter Jr" in message
    assert "B. Adebayo" in message
    assert "Full lineup:" in message
    assert "```text" in message
    assert "ΔPTS" not in message
    assert "ΔMIN" not in message
    assert "TM" in message
    assert "TIP" in message
    assert "730p" in message
    assert "UT" in message
    assert "Lineup Summary" not in message
    assert "Required players:" in message
    assert "```text" in message
    assert "M. Jordan" in message and "OKC" in message
    assert "Note: ignored overrides required for B. Adebayo." in message
    assert "Ignored players:" in message
    ignored_block = message.split("Ignored players:", 1)[1]
    in_lineup_idx = ignored_block.index("B. Adebayo")
    other_idx = ignored_block.index("U. Player")
    assert in_lineup_idx < other_idx

    print("\n---\n", message, "\n---\n")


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
    assert "Changes:" not in message
    assert "Full lineup:" not in message
    assert "Required players:" not in message
    assert "Ignored players:" not in message

    print("\n---\n", message, "\n---\n")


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
    assert "🚨 ETR Opto changed (ETR 2m | FL 20m)" in message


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
        "🚨 ETR/FL Averaged Opto changed (ETR 2m | FL 20m)\n"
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
        "🚨 ETR Opto changed (ETR 2m | FL 20m)\n"
        "Total: 65.0 pts (Δ +5.0) | $13,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "PG ➕ N. Player (25.0) ➖ O. Player\n"
        "```\n"
        "Moves:\n"
        "```text\n"
        "🔁 Z. LaVine: G → SG\n"
        "```\n"
        "Full lineup:\n"
        "```text\n"
        "PS  PLAYER     TM  TIP    SAL   PTS\n"
        "PG  N. Player      730p  5000  25.0\n"
        "SG  Z. LaVine      800p  8000  40.0\n"
        "```"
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
        "🚨 ETR Opto changed (ETR 2m | FL 20m)\n"
        "Note: ignored overrides required for P. A, P. B.\n"
        "Total: 30.0 pts (Δ +0.0) | $5,000\n"
        "\n"
        "Full lineup:\n"
        "```text\n"
        "PS  PLAYER  TM   TIP    SAL   PTS\n"
        "PG  P. A    LAL  800p  5000  30.0\n"
        "```\n"
        "Ignored players:\n"
        "```text\n"
        "P. A  LAL\n"
        "P. B\n"
        "P. C\n"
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
    assert "🚨 ETR/FL Averaged Opto changed (ETR n/a | FL 7m)" in message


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
    assert "🚨 ETR Opto changed (ETR 2m)" in message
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
    assert "🚨 ETR Opto changed (ETR 2m | FL n/a)" in message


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
    assert "Note: ignored overrides required for P. A, P. B." in message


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
    assert "Moves:" in message
    assert "```text" in message
    assert "🔁 Z. LaVine: G → SG" in message
    assert "🔁 I. Okoro: SG → SF" in message
    assert "Changes:" not in message
    assert "➕" not in message
    assert "➖" not in message

    print("\n---\n", message, "\n---\n")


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
    assert "Changes:" in message
    assert "Moves:" in message
    assert "```text" in message
    assert "🔁 Z. LaVine: G → SG" in message
    assert "➕" in message
    assert "➖" in message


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
    assert "Moves:" in message
    assert "```text" in message
    assert "🔁 P. A: SG → UT" in message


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
    assert "Moves:" not in message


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
        "removed": [{"Name": "Player B", "Position": "SG", "Salary": 6000}],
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
    assert "Changes:" in message
    assert "➕" in message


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
    assert "Changes:" not in message
    assert "Full lineup:" not in message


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
        "removed": [{"Name": "Player B", "Position": "SG", "Salary": 6000}],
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
    assert "Changes:" in message
    assert "Full lineup:" in message
