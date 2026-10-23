"""The lineup card's Swap-in logo rows, through the notifications entry point."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import cast

import pytest
from dfs_common.discord import WebhookSender

from nba_sheet.services import lineup_notification_rendering as rendering
from nba_sheet.services import topn_structure_notification_state as topn_state
from nba_sheet.services.notifications_pipeline import handle_notifications_and_changes
from nba_sheet.services.types import LineupEntry, LineupResult, OptimalLineups
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    FixedClock,
    InMemoryNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
    projection_table,
)

ETR = "ETR DK Points"
LOGO = "https://a.espncdn.com/i/teamlogos/nba/500/{}.png"


@pytest.fixture(autouse=True)
def _temp_topn_state_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(topn_state, "TOPN_NOTIFICATION_STATE_FILE_OVERRIDE", tmp_path / "topn_notification_state.json")


def _entry(name: str, position: str, points: float, team: str = "MIN") -> LineupEntry:
    return lineup_entry(ETR, name, position, points, team=team)


def _notify(
    sender: RecordingSender,
    old: LineupResult,
    new: LineupResult,
    baseline: dict,
    etr_points: dict[str, tuple[float, float]],
    *,
    discord_components_v2: bool = True,
) -> None:
    store = InMemoryNotificationStateStore(
        {
            ETR: {
                "current_lineup": old,
                "last_notified_lineup": old,
                "last_notified_projections": baseline,
                "pending_bootstrap_notification": False,
                "undelivered": False,
                "undelivered_debug_note": None,
            }
        }
    )
    optimal: OptimalLineups = {ETR: new}
    handle_notifications_and_changes(
        optimal,
        cast(WebhookSender, sender),
        required_players=[],
        ignored_players=[],
        constraint_conflicts=[],
        etr_data_available=True,
        combined_dict={},
        notify_lineups={ETR: True},
        send_notifications=True,
        etr_last_updated=FIXED_NOW - timedelta(minutes=1),
        flabs_last_updated=None,
        lineup_notification_delta_threshold=0.0,
        etr_dict=projection_table(etr_points),
        flabs_dict={},
        combined_all_dict={},
        state_store=store,
        clock=FixedClock(),
        discord_components_v2=discord_components_v2,
        spreadsheet_id="SHEET",
    )


def _components(sender: RecordingSender) -> list[dict]:
    assert len(sender.components) == 1
    return sender.components[0][0]["components"]


def _section(text: str, team: str, logo_code: str) -> dict:
    return {
        "type": 9,
        "components": [{"type": 10, "content": text}],
        "accessory": {"type": 11, "media": {"url": LOGO.format(logo_code)}, "description": team},
    }


def test_multi_swap_has_one_row_per_swap_in_with_the_player_each_replaced() -> None:
    old = opto(ETR, [_entry("Ace", "PG", 40.0), _entry("Ellis", "SG", 40.0), _entry("Fox", "SF", 40.0)])
    new = opto(
        ETR,
        [_entry("Ace", "PG", 40.0), _entry("Barrett", "SG", 46.0, "TOR"), _entry("Gray", "SF", 41.0, "BOS")],
    )
    baseline = {
        "Barrett": {"points": 40.0, "minutes": 28},
        "Ellis": {"points": 31.0, "minutes": 30},
        "Gray": {"points": 41.0, "minutes": 30},
        "Fox": {"points": 41.2, "minutes": 30},
    }
    sender = RecordingSender()

    _notify(
        sender,
        old,
        new,
        baseline,
        {"Barrett": (46.4, 32), "Ellis": (29.8, 30), "Gray": (41.0, 30), "Fox": (40.0, 30)},
    )

    rows = _components(sender)[1:3]
    assert rows == [
        _section("**+ Barrett** · TOR SG\n+6.4 pts · 28→32 min · for Ellis −1.2", "TOR", "tor"),
        _section("**+ Gray** · BOS SF\nfor Fox −1.2", "BOS", "bos"),
    ]


@pytest.mark.parametrize(
    ("roster", "espn"),
    [
        ("GSW", "gs"),
        ("GS", "gs"),
        ("NOP", "no"),
        ("NO", "no"),
        ("SAS", "sa"),
        ("SA", "sa"),
        ("NYK", "ny"),
        ("NY", "ny"),
        ("WAS", "wsh"),
        ("UTA", "utah"),
        ("UTAH", "utah"),
        ("PHO", "phx"),
        ("BRK", "bkn"),
        ("LAL", "lal"),
    ],
)
def test_logo_uses_the_espn_code_for_a_roster_code(roster: str, espn: str) -> None:
    old = opto(ETR, [_entry("Bee", "SG", 50.0)])
    new = opto(ETR, [_entry("Cee", "SG", 52.0, roster)])
    sender = RecordingSender()

    _notify(sender, old, new, {"Cee": {"points": 48.0, "minutes": 30}}, {"Cee": (52.0, 30)})

    assert _components(sender)[1] == _section(f"**+ Cee** · {roster} SG\n+4.0 pts · for Bee", roster, espn)


def test_unknown_team_code_gets_a_plain_text_row() -> None:
    old = opto(ETR, [_entry("Bee", "SG", 50.0)])
    new = opto(ETR, [_entry("Cee", "SG", 52.0, team="XYZ")])
    sender = RecordingSender()

    _notify(sender, old, new, {"Cee": {"points": 48.0, "minutes": 30}}, {"Cee": (52.0, 30)})

    assert _components(sender)[1] == {"type": 10, "content": "**+ Cee** · XYZ SG\n+4.0 pts · for Bee"}


def test_unmapped_team_gets_a_plain_text_row() -> None:
    old = opto(ETR, [_entry("Bee", "SG", 50.0)])
    new = opto(ETR, [_entry("Cee", "SG", 52.0, team="")])
    sender = RecordingSender()

    _notify(sender, old, new, {"Cee": {"points": 48.0, "minutes": 30}}, {"Cee": (52.0, 30)})

    assert _components(sender)[1] == {"type": 10, "content": "**+ Cee** · SG\n+4.0 pts · for Bee"}


def test_custom_name_shortcut_appears_in_the_logo_row_exactly_as_in_the_text(tmp_path: Path, monkeypatch) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text(json.dumps({"Giannis Antetokounmpo": "Greek", "Nikola Jokic": "Joker"}))
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    old = opto(ETR, [_entry("Nikola Jokic", "C", 50.0)])
    new = opto(ETR, [_entry("Giannis Antetokounmpo", "C", 52.0, "MIL")])
    baseline = {"Giannis Antetokounmpo": {"points": 48.0, "minutes": 30}, "Nikola Jokic": {"points": 50, "minutes": 30}}
    points = {"Giannis Antetokounmpo": (52.0, 30), "Nikola Jokic": (49.0, 30)}
    card_sender, text_sender = RecordingSender(), RecordingSender()

    _notify(card_sender, old, new, baseline, points)
    _notify(text_sender, old, new, baseline, points, discord_components_v2=False)

    row = "**+ Greek** · MIL C\n+4.0 pts · for Joker −1.0"
    assert _components(card_sender)[1] == _section(row, "MIL", "mil")
    assert text_sender.messages == [
        "**ETR** ↗ 52.0 (+2.0) · +Greek\n"
        "-# Why: Greek +4.0 · Joker −1.0 · ETR 1m · FL n/a\n"
        "```diff\n  POS PLAYER  TM  SAL  PTS\n+ C   Greek   MIL 5.0 52.0\n- C   Joker   MIN 5.0 50.0\n```"
    ]
