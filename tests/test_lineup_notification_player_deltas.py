from __future__ import annotations

import json
from typing import Any, cast

import pytest

from nba_sheet.services import lineup_handler
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import LineupResult, OptimalLineups, ProjectionTable

ETR = "ETR DK Points"


class _RecordingSender:
    def __init__(self) -> None:
        self.messages: list[str] = []

    def send_message(self, message: str) -> None:
        self.messages.append(message)


def _table(rows: dict[str, tuple[float, float]], field: str = "DK Points") -> ProjectionTable:
    return cast(
        ProjectionTable, {name: {"Name": name, field: pts, "Minutes": mins} for name, (pts, mins) in rows.items()}
    )


def _opto(metric: str, table: ProjectionTable, slots: list[tuple[str, str]], field: str = "DK Points") -> LineupResult:
    lineup = [
        {
            "Name": name,
            "Position": position,
            "Team": "MIN",
            "Salary": 5000,
            "Minutes": table[name]["Minutes"],
            metric: table[name][field],
        }
        for position, name in slots
    ]
    return cast(
        LineupResult,
        {
            "Lineup": lineup,
            "Total Salary": 5000 * len(lineup),
            f"Total {metric}": sum(float(player[metric]) for player in lineup),
        },
    )


def _notify(
    sender: _RecordingSender,
    optimal_lineups: OptimalLineups,
    *,
    etr_dict: ProjectionTable | None = None,
    flabs_dict: ProjectionTable | None = None,
    combined_dict: ProjectionTable | None = None,
    send_notifications: bool = True,
    notify_lineups: dict[str, bool] | None = None,
) -> None:
    handle_notifications_and_changes(
        optimal_lineups,
        cast(Any, sender),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict=combined_dict or {},
        notify_lineups=notify_lineups if notify_lineups is not None else {ETR: True},
        send_notifications=send_notifications,
        lineup_notification_delta_threshold=0.0,
        etr_dict=etr_dict or {},
        flabs_dict=flabs_dict or {},
    )


TABLE_A = _table(
    {
        "Ace": (30.0, 32.0),
        "Bee": (25.0, 30.0),
        "Cee": (20.0, 28.0),
        "Dee": (0.0, 0.0),
        "Eff": (18.0, 26.0),
        "Hal": (21.0, 29.0),
    }
)
TABLE_B = _table(
    {
        "Ace": (31.5, 33.0),
        "Bee": (25.0, 30.0),
        "Cee": (19.0, 27.0),
        "Dee": (28.0, 30.0),
        "Eff": (22.0, 29.0),
        "Gee": (15.0, 24.0),
        "Hal": (21.0, 29.0),
    }
)
SLOTS_A = [("PG", "Ace"), ("SG", "Bee"), ("SF", "Cee"), ("PF", "Hal")]
SLOTS_B = [("PG", "Ace"), ("SG", "Dee"), ("SF", "Eff"), ("PF", "Gee")]


def test_second_notification_shows_player_deltas_since_first_notification(temp_lineup_file) -> None:
    sender = _RecordingSender()

    _notify(sender, {ETR: _opto(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)
    _notify(sender, {ETR: _opto(ETR, TABLE_B, SLOTS_B)}, etr_dict=TABLE_B)

    assert len(sender.messages) == 2
    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 96.5 pts (Δ +0.5) | $20,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Dee (28.0 🟢+28.0, 🟢+30.0 min) ➖ Bee\n"
        "SF ➕ Eff (22.0 🟢+4.0, 🟢+3.0 min)   ➖ Cee\n"
        "PF ➕ Gee (15.0)                      ➖ Hal\n"
        "```\n"
        "Full lineup:\n"
        "```text\n"
        "PS  PLAYER  TM   TIP   SAL   PTS\n"
        "PG  Ace     MIN  ?    5000  31.5\n"
        "SG  Dee     MIN  ?    5000  28.0\n"
        "SF  Eff     MIN  ?    5000  22.0\n"
        "PF  Gee     MIN  ?    5000  15.0\n"
        "```"
    )
    saved = lineup_handler.load_notification_state()[ETR]
    assert saved["last_notified_projections"] == {
        "Ace": {"points": 31.5, "minutes": 33.0},
        "Bee": {"points": 25.0, "minutes": 30.0},
        "Cee": {"points": 19.0, "minutes": 27.0},
        "Dee": {"points": 28.0, "minutes": 30.0},
        "Eff": {"points": 22.0, "minutes": 29.0},
        "Gee": {"points": 15.0, "minutes": 24.0},
        "Hal": {"points": 21.0, "minutes": 29.0},
    }


def _full_lineup(rows: list[tuple[str, str, str]]) -> str:
    lines = ["PS  PLAYER  TM   TIP   SAL   PTS"]
    lines += [f"{pos}  {name:<6}  MIN  ?    5000  {pts:>4}" for pos, name, pts in rows]
    return "Full lineup:\n```text\n" + "\n".join(lines) + "\n```"


def test_unchanged_projection_shows_no_delta_and_drop_shows_negative_delta(temp_lineup_file) -> None:
    sender = _RecordingSender()
    table_c = _table(
        {
            "Ace": (30.0, 32.0),
            "Bee": (25.0, 30.0),
            "Cee": (19.0, 27.0),
            "Hal": (21.0, 29.0),
        }
    )

    _notify(sender, {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    _notify(sender, {ETR: _opto(ETR, table_c, [("PG", "Hal"), ("SG", "Cee")])}, etr_dict=table_c)

    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 40.0 pts (Δ -15.0) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "PG ➕ Hal (21.0)                    ➖ Ace\n"
        "SG ➕ Cee (19.0 🔻-1.0, 🔻-1.0 min) ➖ Bee\n"
        "```\n" + _full_lineup([("PG", "Hal", "21.0"), ("SG", "Cee", "19.0")])
    )


def test_old_state_without_snapshot_loads_without_resending_then_first_message_has_blank_deltas(
    temp_lineup_file,
) -> None:
    sender = _RecordingSender()
    old_opto = _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])
    temp_lineup_file.write_text(
        json.dumps(
            {
                ETR: {
                    "current_lineup": old_opto,
                    "last_notified_lineup": old_opto,
                    "pending_bootstrap_notification": False,
                }
            }
        ),
        encoding="utf-8",
    )

    _notify(sender, {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    assert sender.messages == []
    assert lineup_handler.load_notification_state()[ETR]["last_notified_projections"] is None

    _notify(sender, {ETR: _opto(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Eff")])}, etr_dict=TABLE_B)

    assert sender.messages == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 53.5 pts (Δ -1.5) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Eff (22.0) ➖ Bee\n"
        "```\n" + _full_lineup([("PG", "Ace", "31.5"), ("SG", "Eff", "22.0")])
    ]
    saved = lineup_handler.load_notification_state()[ETR]["last_notified_projections"]
    assert saved is not None
    assert saved["Eff"] == {"points": 22.0, "minutes": 29.0}


@pytest.mark.parametrize(
    ("send_notifications", "notify_lineups"),
    [
        pytest.param(False, {ETR: True}, id="dry_run"),
        pytest.param(True, {ETR: False}, id="muted_metric"),
    ],
)
def test_unsent_run_keeps_baseline_so_next_message_measures_since_last_notification(
    temp_lineup_file, send_notifications: bool, notify_lineups: dict[str, bool]
) -> None:
    sender = _RecordingSender()
    _notify(sender, {ETR: _opto(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)

    _notify(
        sender,
        {ETR: _opto(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Dee")])},
        etr_dict=TABLE_B,
        send_notifications=send_notifications,
        notify_lineups=notify_lineups,
    )
    assert len(sender.messages) == 1
    saved = lineup_handler.load_notification_state()[ETR]["last_notified_projections"]
    assert saved is not None
    assert saved["Eff"] == {"points": 18.0, "minutes": 26.0}

    table_c = _table({"Ace": (31.5, 33.0), "Dee": (28.0, 30.0), "Eff": (24.0, 30.0)})
    _notify(sender, {ETR: _opto(ETR, table_c, [("PG", "Ace"), ("SG", "Eff")])}, etr_dict=table_c)

    # Player deltas, total change and added/removed are all measured against run 1, the last
    # notification, not the unsent run 2 (Ace + Dee, Eff at 22.0 / 29 min).
    assert sender.messages[1:] == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 55.5 pts (Δ -40.5) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Eff (24.0 🟢+6.0, 🟢+4.0 min) ➖ Bee\n"
        "SF                                  ➖ Cee\n"
        "PF                                  ➖ Hal\n"
        "```\n" + _full_lineup([("PG", "Ace", "31.5"), ("SG", "Eff", "24.0")])
    ]


def test_minutes_only_change_shows_minutes_delta_without_points_delta(temp_lineup_file) -> None:
    sender = _RecordingSender()
    table_b = _table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Hal": (21.0, 33.5)})

    _notify(sender, {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    _notify(sender, {ETR: _opto(ETR, table_b, [("PG", "Ace"), ("SG", "Hal")])}, etr_dict=table_b)

    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 51.0 pts (Δ -4.0) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Hal (21.0, 🟢+4.5 min) ➖ Bee\n"
        "```\n" + _full_lineup([("PG", "Ace", "30.0"), ("SG", "Hal", "21.0")])
    )


@pytest.mark.parametrize(
    ("metric", "display_name", "table_kwarg", "projection_field"),
    [
        pytest.param("FL DK Points", "FL", "flabs_dict", "DK Points", id="fl"),
        pytest.param("Averaged DK Points", "ETR/FL Averaged", "combined_dict", "Avg DK Points", id="averaged"),
    ],
)
def test_each_metric_measures_player_deltas_on_its_own_projection_table(
    temp_lineup_file, metric: str, display_name: str, table_kwarg: str, projection_field: str
) -> None:
    sender = _RecordingSender()
    table_a = _table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Eff": (18.0, 26.0)}, projection_field)
    table_b = _table({"Ace": (31.0, 32.0), "Bee": (25.0, 30.0), "Eff": (20.5, 26.0)}, projection_field)
    notify_lineups = {metric: True}
    # The ETR table disagrees on purpose: only the Metric's own table may feed its Player deltas.
    etr_noise = _table({"Eff": (99.0, 40.0)})

    _notify(
        sender,
        {metric: _opto(metric, table_a, [("PG", "Ace"), ("SG", "Bee")], projection_field)},
        etr_dict=etr_noise,
        notify_lineups=notify_lineups,
        flabs_dict=table_a if table_kwarg == "flabs_dict" else None,
        combined_dict=table_a if table_kwarg == "combined_dict" else None,
    )
    _notify(
        sender,
        {metric: _opto(metric, table_b, [("PG", "Ace"), ("SG", "Eff")], projection_field)},
        etr_dict=etr_noise,
        notify_lineups=notify_lineups,
        flabs_dict=table_b if table_kwarg == "flabs_dict" else None,
        combined_dict=table_b if table_kwarg == "combined_dict" else None,
    )

    assert sender.messages[1] == (
        f"🚨 {display_name} Opto changed (ETR n/a | FL n/a)\n"
        "Total: 51.5 pts (Δ -3.5) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Eff (20.5 🟢+2.5) ➖ Bee\n"
        "```\n" + _full_lineup([("PG", "Ace", "31.0"), ("SG", "Eff", "20.5")])
    )
