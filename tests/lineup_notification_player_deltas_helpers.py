"""Test helpers for the lineup notification player-deltas tests: notify driver, projection tables, diff block."""

from __future__ import annotations

from typing import cast

from dfs_common.discord import WebhookSender

from nba_sheet.services.lineup_handler import NotificationStateStore
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import OptimalLineups, ProjectionTable
from tests.lineup_notification_helpers import (
    FixedClock,
    InMemoryTopNNotificationStateStore,
    RecordingSender,
    opto_from_table,
    projection_table,
    quiet_notification_settings,
)

ETR = "ETR DK Points"


def notify(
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
        settings=quiet_notification_settings(
            notify_lineups=notify_lineups if notify_lineups is not None else {ETR: True},
            send_notifications=send_notifications,
            lineup_notification_delta_threshold=0.0,
        ),
        etr_dict=etr_dict or {},
        flabs_dict=flabs_dict or {},
        combined_all_dict=combined_dict or {},
        state_store=store,
        topn_state_store=InMemoryTopNNotificationStateStore(),
        clock=FixedClock(),
    )


def notify_etr(
    sender: RecordingSender, store: NotificationStateStore, table: ProjectionTable, slots: list[tuple[str, str]]
) -> None:
    """Notify the ETR Metric for an Opto of ``slots`` drawn from ``table``, which is also the ETR projection table."""
    notify(sender, store, {ETR: opto_from_table(ETR, table, slots)}, etr_dict=table)


TABLE_A = projection_table(
    {
        "Ace": (30.0, 32.0),
        "Bee": (25.0, 30.0),
        "Cee": (20.0, 28.0),
        "Dee": (0.0, 0.0),
        "Eff": (18.0, 26.0),
        "Hal": (21.0, 29.0),
    }
)


TABLE_B = projection_table(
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


def diff_table(rows: list[tuple[str, str, str, str]]) -> str:
    """The expected ```diff block from ``(marker, slot, name, points)`` rows.

    These fixtures use team MIN and a $5,000 salary; display names vary in length.
    """
    name_width = max(6, *(len(name) for _, _, name, _ in rows))
    lines = ["  POS PLAYER" + " " * (name_width - 6) + "  TM  SAL  PTS"]
    lines.extend(f"{marker} {pos:<3} {name:<{name_width}}  MIN 5.0 {pts:>3}" for marker, pos, name, pts in rows)
    return "```diff\n" + "\n".join(lines) + "\n```"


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
