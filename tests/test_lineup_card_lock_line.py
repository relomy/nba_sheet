"""Lock line of the lineup card, through the notifications entry point."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import cast

from nba_sheet.services import lineup_notification_rendering as rendering
from nba_sheet.services.types import LineupEntry, LineupResult
from tests.lineup_card_helpers import (
    ETR,
    ETR_TS,
    OLD_PAIR,
    _temp_topn_state_file,  # noqa: F401 - autouse fixture; removing this import drops state-file isolation
    card_entry,
    notify,
    stored_state,
    text_block,
)
from tests.lineup_notification_helpers import FIXED_NOW, InMemoryNotificationStateStore, RecordingSender, opto


def _tipped(entry: LineupEntry, tip: datetime | None) -> LineupEntry:
    """``entry`` with the tip-off fields the pipeline sets from the schedule."""
    if tip is None:
        return entry
    return cast(
        LineupEntry,
        {**entry, "TipoffUtc": tip.strftime("%Y-%m-%dT%H:%M:%SZ"), "TipoffSortKey": str(int(tip.timestamp()))},
    )


def _tipped_pair(ace_tip: datetime | None, cee_tip: datetime | None, cee_name: str = "Cee") -> LineupResult:
    return opto(
        ETR,
        [
            _tipped(card_entry(ETR, "Ace", "PG", 50.0), ace_tip),
            _tipped(card_entry(ETR, cee_name, "SG", 52.0, 5100), cee_tip),
        ],
    )


def _lock_card_header(lock_line: str | None) -> dict:
    lines = f"## 102.0 ▲ +2.0\n**ETR Opto** · 1 swap\n-# data updated <t:{ETR_TS}:R>"
    return text_block(lines if lock_line is None else f"{lines}\n{lock_line}")


def _send_tipped(new: LineupResult) -> RecordingSender:
    sender = RecordingSender()
    store = InMemoryNotificationStateStore({ETR: stored_state(OLD_PAIR, projections={})})
    notify(sender, store, {ETR: new})
    return sender


def test_lock_line_names_every_player_of_the_next_lock() -> None:
    tip = FIXED_NOW + timedelta(minutes=23)

    sender = _send_tipped(_tipped_pair(tip, tip))

    assert sender.components[0][0]["components"][0] == _lock_card_header(
        f"-# Ace · Cee lock <t:{int(tip.timestamp())}:R>"
    )


def test_lock_line_skips_games_that_have_started() -> None:
    started, upcoming = FIXED_NOW - timedelta(minutes=30), FIXED_NOW + timedelta(hours=2)

    sender = _send_tipped(_tipped_pair(started, upcoming))

    assert sender.components[0][0]["components"][0] == _lock_card_header(
        f"-# Cee lock <t:{int(upcoming.timestamp())}:R>"
    )


def test_lock_line_is_left_out_without_tip_data() -> None:
    sender = _send_tipped(_tipped_pair(None, None))

    assert sender.components[0][0]["components"][0] == _lock_card_header(None)


def test_lock_line_is_left_out_once_every_game_has_started() -> None:
    sender = _send_tipped(_tipped_pair(FIXED_NOW - timedelta(hours=1), FIXED_NOW))

    assert sender.components[0][0]["components"][0] == _lock_card_header(None)


def test_lock_line_uses_name_shortcuts(tmp_path, monkeypatch) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text('{"Giannis Antetokounmpo": "Greek"}')
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    tip = FIXED_NOW + timedelta(minutes=5)

    sender = _send_tipped(_tipped_pair(None, tip, cee_name="Giannis Antetokounmpo"))

    assert sender.components[0][0]["components"][0] == _lock_card_header(f"-# Greek lock <t:{int(tip.timestamp())}:R>")
    assert sender.components[0][0]["components"][2] == text_block(
        "```diff\n  POS PLAYER  TM  SAL  PTS\n  PG  Ace     MIN 5.0 50.0\n+ SG  Greek   MIN 5.1 52.0\n\n- SG  Bee     MIN 5.1 50.0\n```"
    )
