from __future__ import annotations

import json
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_handler import JsonFileNotificationStateStore, NotificationStateStore
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import LineupResult, OptimalLineups, ProjectionTable
from tests.lineup_notification_fakes import FixedClock, InMemoryNotificationStateStore, RecordingSender

ETR = "ETR DK Points"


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
    sender: RecordingSender,
    store: NotificationStateStore,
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
        cast(WebhookSender, sender),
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
        state_store=store,
        clock=FixedClock(),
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


def test_second_notification_shows_player_deltas_since_first_notification() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    _notify(sender, store, {ETR: _opto(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)
    _notify(sender, store, {ETR: _opto(ETR, TABLE_B, SLOTS_B)}, etr_dict=TABLE_B)

    assert len(sender.messages) == 2
    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 96.5 pts (Δ +0.5) | $20,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Dee (28.0) ➖ Bee\n"
        "SF ➕ Eff (22.0) ➖ Cee\n"
        "PF ➕ Gee (15.0) ➖ Hal\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Dee  🟢+28.0 pts  🟢+30.0 min\n"
        "Eff  🟢+4.0 pts   🟢+3.0 min\n"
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
    saved = store.load()[ETR]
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


def test_unchanged_projection_shows_no_delta_and_drop_shows_negative_delta() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_c = _table(
        {
            "Ace": (30.0, 32.0),
            "Bee": (25.0, 30.0),
            "Cee": (19.0, 27.0),
            "Hal": (21.0, 29.0),
        }
    )

    _notify(sender, store, {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    _notify(sender, store, {ETR: _opto(ETR, table_c, [("PG", "Hal"), ("SG", "Cee")])}, etr_dict=table_c)

    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 40.0 pts (Δ -15.0) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "PG ➕ Hal (21.0) ➖ Ace\n"
        "SG ➕ Cee (19.0) ➖ Bee\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Cee  🔴-1.0 pts  🔴-1.0 min\n"
        "```\n" + _full_lineup([("PG", "Hal", "21.0"), ("SG", "Cee", "19.0")])
    )


def test_old_state_without_snapshot_loads_without_resending_then_first_message_has_blank_deltas(tmp_path) -> None:
    sender = RecordingSender()
    state_file = tmp_path / "optimized_lineups.json"
    store = JsonFileNotificationStateStore(state_file)
    old_opto = _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])
    # State written before Player deltas existed has no "last_notified_projections".
    state_file.write_text(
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

    _notify(sender, store, {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    assert sender.messages == []
    assert store.load() == {
        ETR: {
            "current_lineup": old_opto,
            "last_notified_lineup": old_opto,
            "last_notified_projections": None,
            "pending_bootstrap_notification": False,
        }
    }

    new_opto = _opto(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Eff")])
    _notify(sender, store, {ETR: new_opto}, etr_dict=TABLE_B)

    assert sender.messages == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 53.5 pts (Δ -1.5) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Eff (22.0) ➖ Bee\n"
        "```\n" + _full_lineup([("PG", "Ace", "31.5"), ("SG", "Eff", "22.0")])
    ]
    assert store.load() == {
        ETR: {
            "current_lineup": new_opto,
            "last_notified_lineup": new_opto,
            "last_notified_projections": {
                "Ace": {"points": 31.5, "minutes": 33.0},
                "Bee": {"points": 25.0, "minutes": 30.0},
                "Cee": {"points": 19.0, "minutes": 27.0},
                "Dee": {"points": 28.0, "minutes": 30.0},
                "Eff": {"points": 22.0, "minutes": 29.0},
                "Gee": {"points": 15.0, "minutes": 24.0},
                "Hal": {"points": 21.0, "minutes": 29.0},
            },
            "pending_bootstrap_notification": False,
        }
    }


@pytest.mark.parametrize(
    ("send_notifications", "notify_lineups"),
    [
        pytest.param(False, {ETR: True}, id="dry_run"),
        pytest.param(True, {ETR: False}, id="muted_metric"),
    ],
)
def test_unsent_run_keeps_baseline_so_next_message_measures_since_last_notification(
    send_notifications: bool, notify_lineups: dict[str, bool]
) -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    opto_a = _opto(ETR, TABLE_A, SLOTS_A)
    opto_b = _opto(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Dee")])
    _notify(sender, store, {ETR: opto_a}, etr_dict=TABLE_A)

    _notify(
        sender,
        store,
        {ETR: opto_b},
        etr_dict=TABLE_B,
        send_notifications=send_notifications,
        notify_lineups=notify_lineups,
    )
    # Only run 1 sent. Run 2 moved the current Opto forward but kept run 1's Opto and snapshot.
    assert sender.messages == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 96.0 pts (Δ +0.0) | $20,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "PG ➕ Ace (30.0)\n"
        "SG ➕ Bee (25.0)\n"
        "SF ➕ Cee (20.0)\n"
        "PF ➕ Hal (21.0)\n"
        "```\n"
        + _full_lineup([("PG", "Ace", "30.0"), ("SG", "Bee", "25.0"), ("SF", "Cee", "20.0"), ("PF", "Hal", "21.0")])
    ]
    assert store.load() == {
        ETR: {
            "current_lineup": opto_b,
            "last_notified_lineup": opto_a,
            "last_notified_projections": {
                "Ace": {"points": 30.0, "minutes": 32.0},
                "Bee": {"points": 25.0, "minutes": 30.0},
                "Cee": {"points": 20.0, "minutes": 28.0},
                "Dee": {"points": 0.0, "minutes": 0.0},
                "Eff": {"points": 18.0, "minutes": 26.0},
                "Hal": {"points": 21.0, "minutes": 29.0},
            },
            "pending_bootstrap_notification": False,
        }
    }

    table_c = _table({"Ace": (31.5, 33.0), "Dee": (28.0, 30.0), "Eff": (24.0, 30.0)})
    _notify(sender, store, {ETR: _opto(ETR, table_c, [("PG", "Ace"), ("SG", "Eff")])}, etr_dict=table_c)

    # Player deltas, total change and added/removed are all measured against run 1, the last
    # notification, not the unsent run 2 (Ace + Dee, Eff at 22.0 / 29 min).
    assert sender.messages[1:] == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 55.5 pts (Δ -40.5) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Eff (24.0) ➖ Bee\n"
        "SF               ➖ Cee\n"
        "PF               ➖ Hal\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Eff  🟢+6.0 pts  🟢+4.0 min\n"
        "```\n" + _full_lineup([("PG", "Ace", "31.5"), ("SG", "Eff", "24.0")])
    ]


def test_minutes_only_change_shows_minutes_delta_without_points_delta() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_b = _table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Hal": (21.0, 33.5)})

    _notify(sender, store, {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee")])}, etr_dict=TABLE_A)
    _notify(sender, store, {ETR: _opto(ETR, table_b, [("PG", "Ace"), ("SG", "Hal")])}, etr_dict=table_b)

    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 51.0 pts (Δ -4.0) | $10,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SG ➕ Hal (21.0) ➖ Bee\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Hal  🟢+4.5 min\n"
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
    metric: str, display_name: str, table_kwarg: str, projection_field: str
) -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    table_a = _table({"Ace": (30.0, 32.0), "Bee": (25.0, 30.0), "Eff": (18.0, 26.0)}, projection_field)
    table_b = _table({"Ace": (31.0, 32.0), "Bee": (25.0, 30.0), "Eff": (20.5, 26.0)}, projection_field)
    notify_lineups = {metric: True}
    # The ETR table disagrees on purpose: only the Metric's own table may feed its Player deltas.
    etr_noise = _table({"Eff": (99.0, 40.0)})

    _notify(
        sender,
        store,
        {metric: _opto(metric, table_a, [("PG", "Ace"), ("SG", "Bee")], projection_field)},
        etr_dict=etr_noise,
        notify_lineups=notify_lineups,
        flabs_dict=table_a if table_kwarg == "flabs_dict" else None,
        combined_dict=table_a if table_kwarg == "combined_dict" else None,
    )
    _notify(
        sender,
        store,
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
        "SG ➕ Eff (20.5) ➖ Bee\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "Eff  🟢+2.5 pts\n"
        "```\n" + _full_lineup([("PG", "Ace", "31.0"), ("SG", "Eff", "20.5")])
    )


GARLAND_BEFORE = {
    "Jalen Brunson": (48.0, 36.0),
    "Anthony Edwards": (47.0, 37.0),
    "Darius Garland": (37.4, 30.0),
    "Kevin Ellis": (30.0, 27.5),
}
GARLAND_AFTER = {
    "Jalen Brunson": (48.0, 36.0),
    "Anthony Edwards": (47.0, 37.0),
    "Darius Garland": (40.2, 33.0),
    "Kevin Ellis": (30.0, 26.0),
}


def test_deltas_block_lists_added_players_with_aligned_points_and_minutes_columns() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = _table(GARLAND_BEFORE)
    after = _table(GARLAND_AFTER)

    _notify(
        sender,
        store,
        {ETR: _opto(ETR, before, [("PG", "Jalen Brunson"), ("SG", "Anthony Edwards")])},
        etr_dict=before,
    )
    _notify(
        sender,
        store,
        {
            ETR: _opto(
                ETR,
                after,
                [("PG", "Jalen Brunson"), ("SG", "Anthony Edwards"), ("SF", "Darius Garland"), ("PF", "Kevin Ellis")],
            )
        },
        etr_dict=after,
    )

    # Garland has a points and a minutes delta; Ellis a minutes-only delta, so his points cell is blank padding.
    # Brunson and Edwards stay in the lineup, so they get no row.
    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 165.2 pts (Δ +70.2) | $20,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SF ➕ D. Garland (40.2)\n"
        "PF ➕ K. Ellis (30.0)\n"
        "```\n"
        "Deltas:\n"
        "```text\n"
        "D. Garland  🟢+2.8 pts  🟢+3.0 min\n"
        "K. Ellis                🔴-1.5 min\n"
        "```\n"
        "Full lineup:\n"
        "```text\n"
        "PS  PLAYER      TM   TIP   SAL   PTS\n"
        "PG  J. Brunson  MIN  ?    5000  48.0\n"
        "SG  A. Edwards  MIN  ?    5000  47.0\n"
        "SF  D. Garland  MIN  ?    5000  40.2\n"
        "PF  K. Ellis    MIN  ?    5000  30.0\n"
        "```"
    )


def test_changes_lines_stay_in_pre_delta_form_when_deltas_exist() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()
    before = _table(GARLAND_BEFORE)
    after = _table(GARLAND_AFTER)

    _notify(sender, store, {ETR: _opto(ETR, before, [("PG", "Jalen Brunson"), ("SG", "Kevin Ellis")])}, etr_dict=before)
    _notify(
        sender, store, {ETR: _opto(ETR, after, [("PG", "Jalen Brunson"), ("SG", "Darius Garland")])}, etr_dict=after
    )

    assert "Changes:\n```text\nSG ➕ D. Garland (40.2) ➖ K. Ellis\n```\nDeltas:\n" in sender.messages[1]


def test_deltas_block_is_left_out_when_no_added_player_has_a_delta() -> None:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore()

    _notify(sender, store, {ETR: _opto(ETR, TABLE_A, SLOTS_A)}, etr_dict=TABLE_A)
    # Eff keeps its projection, so swapping it in gives a Changes line but no Deltas block.
    _notify(
        sender,
        store,
        {ETR: _opto(ETR, TABLE_A, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Eff"), ("PF", "Hal")])},
        etr_dict=TABLE_A,
    )

    assert sender.messages[1] == (
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 94.0 pts (Δ -2.0) | $20,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "SF ➕ Eff (18.0) ➖ Cee\n"
        "```\n"
        + _full_lineup([("PG", "Ace", "30.0"), ("SG", "Bee", "25.0"), ("SF", "Eff", "18.0"), ("PF", "Hal", "21.0")])
    )


def test_bootstrap_compares_against_previous_run_opto_with_no_player_deltas() -> None:
    sender = RecordingSender()
    new_opto = _opto(ETR, TABLE_B, [("PG", "Ace"), ("SG", "Bee"), ("SF", "Cee"), ("PF", "Dee")])
    store = InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": _opto(ETR, TABLE_A, SLOTS_A),
                "last_notified_lineup": None,
                "last_notified_projections": None,
                "pending_bootstrap_notification": False,
            }
        }
    )

    _notify(sender, store, {ETR: new_opto}, etr_dict=TABLE_B)

    # The total change and Changes are against the previous run's Opto, not an empty baseline.
    # There is no snapshot to measure Player deltas against, so there is no Deltas block.
    assert sender.messages == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 103.5 pts (Δ +7.5) | $20,000\n"
        "\n"
        "Changes:\n"
        "```text\n"
        "PF ➕ Dee (28.0) ➖ Hal\n"
        "```\n"
        + _full_lineup([("PG", "Ace", "31.5"), ("SG", "Bee", "25.0"), ("SF", "Cee", "19.0"), ("PF", "Dee", "28.0")])
    ]
    saved = store.load()[ETR]
    assert saved["last_notified_lineup"] == new_opto


def test_pending_bootstrap_with_unchanged_players_reports_zero_total_change() -> None:
    sender = RecordingSender()
    opto = _opto(ETR, TABLE_A, SLOTS_A)
    store = InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": opto,
                "last_notified_lineup": None,
                "last_notified_projections": None,
                "pending_bootstrap_notification": True,
            }
        }
    )

    _notify(sender, store, {ETR: opto}, etr_dict=TABLE_A)

    assert sender.messages == [
        "🚨 ETR Opto changed (ETR n/a | FL n/a)\n"
        "Total: 96.0 pts (Δ +0.0) | $20,000\n"
        "\n"
        + _full_lineup([("PG", "Ace", "30.0"), ("SG", "Bee", "25.0"), ("SF", "Cee", "20.0"), ("PF", "Hal", "21.0")])
    ]
