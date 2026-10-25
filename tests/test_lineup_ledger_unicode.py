"""Ticket #67: name shortcuts, collisions and wide unicode in the ledger."""

from __future__ import annotations

import json

import pytest

from nba_sheet.services import lineup_notification_rendering as rendering
from tests.lineup_ledger_helpers import (
    ETR,
    _temp_topn_state_file,  # noqa: F401 - autouse fixture; removing this import drops state-file isolation
    assert_delivered,
    card_texts,
    ledger_lineup,
    notify,
    table_and_ledger,
)
from tests.lineup_notification_helpers import (
    RecordingSender,
)


@pytest.mark.parametrize("cards", [True, False])
def test_shortcuts_collisions_and_unicode_share_names_across_table_and_mixed_ledger(
    tmp_path, monkeypatch, cards: bool
) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text(json.dumps({"Stephen Curry": "Chef"}))
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    old = ledger_lineup(
        [
            "Jaylin Williams",
            "Jalen Williams",
            "Olivia Brown",
            "Kenrich Williams",
            "John Brown",
            "James Brown",
            "Stephen Curry",
            "Émile Dupont",
        ],
        40.0,
    )
    new = ledger_lineup(
        [
            "Jalen Williams",
            "Jaylin Williams",
            "Kenrich Williams",
            "John Brown",
            "James Brown",
            "Stephen Curry",
            "王 大明",
            "Alicé Dupont",
        ],
        42.0,
    )
    sender = RecordingSender()

    try:
        notify(sender, old, new, cards=cards)
    finally:
        rendering._load_name_shortcuts.cache_clear()

    ledger = (
        "```diff\n"
        "+ IN  大明 · A.Dupont\n"
        "- OUT O.Brown · É.Dupont\n"
        "\n"
        "↻ MOVE Jalen Williams  SG → PG\n"
        "       Jaylin Williams PG → SG\n"
        "       K.Williams      PF → SF\n"
        "       John Brown      C → PF\n"
        "       James Brown     G → C\n"
        "       Chef            F → G\n"
        "```"
    )
    table, sent_ledger = table_and_ledger(sender)
    assert sent_ledger == ledger
    assert all(
        name in table
        for name in [
            "Jalen Will",
            "Jaylin Wil",
            "K.Williams",
            "John Brown",
            "James Brown",
            "Chef",
            "大明",
            "A.Dupont",
            "É.Dupont",
            "O.Brown",
        ]
    )
    assert table.count("↻") == 6


def test_oversized_unicode_moves_keep_directions_and_retry_the_complete_ledger() -> None:
    names = ["界界界界界界界界界界界界界界界界界界界界", "短", "Ace", "Bee", "Cee", "Dee", "Eff", "Gee"]
    old = ledger_lineup(names, 40.0)
    new = ledger_lineup([*names[1:], names[0]], 42.0)
    failed = RecordingSender(fail_on_calls=(1, 2))

    store = notify(failed, old, new, undelivered=True)

    saved = store.load()[ETR]
    assert (saved["last_notified_lineup"], saved["current_lineup"], saved["undelivered"]) == (old, new, True)
    sender = RecordingSender()
    notify(sender, old, new, store=store)

    [[card]] = sender.components
    contents = card_texts(card)
    ledger = (
        "```diff\n"
        "↻ MOVE 短                      SG → PG\n"
        "       Ace                     SF → SG\n"
        "       Bee                     PF → SF\n"
        "       Cee                     C → PF\n"
        "       Dee                     G → C\n"
        "       Eff                     F → G\n"
        "       Gee                     UT → F\n"
        "       界界界界界界界界界界界… PG → UT\n"
        "```"
    )
    assert contents[-1] == ledger
    assert failed.failed_components == sender.components
    assert failed.failed_messages[0].endswith("───\n" + ledger)
    assert contents[-2].count("↻") == 8
    assert "↻PG" in contents[-2]
    assert "↻UT" in contents[-2]
    assert "· 8 moves" in contents[0]
    assert_delivered(store, new)


@pytest.mark.parametrize("cards", [True, False])
def test_wide_unicode_lists_pack_between_players_and_oversized_collisions_stay_distinct(cards: bool) -> None:
    old = ledger_lineup(
        ["一一一一", "二二二二", "三三三三", "四四四四", "五五五五", "六六六六", "七七七七", "八八八八"], 40.0
    )
    new = ledger_lineup(
        [
            "Jalen abcdefghijklmnopqrstuvwxyzabcdefghijk",
            "Jaylin abcdefghijklmnopqrstuvwxyzabcdefghijk",
            "九九九九",
            "十十十十",
            "王王王王",
            "李李李李",
            "張張張張",
            "劉劉劉劉",
        ],
        42.0,
    )
    sender = RecordingSender()

    notify(sender, old, new, cards=cards)

    ledger = (
        "```diff\n"
        "+ IN  Jalen abcdefghijklmnopqrstuvwxy…\n"
        "+ IN  Jaylin abcdefghijklmnopqrstuvwx…\n"
        "+ IN  九九九九 · 十十十十 · 王王王王\n"
        "+ IN  李李李李 · 張張張張 · 劉劉劉劉\n"
        "- OUT 一一一一 · 二二二二 · 三三三三\n"
        "- OUT 四四四四 · 五五五五 · 六六六六\n"
        "- OUT 七七七七 · 八八八八\n"
        "```"
    )
    if cards:
        [[card]] = sender.components
        assert card["components"][-2] == {"type": 10, "content": ledger}
    else:
        [text] = sender.messages
        assert text.endswith("───\n" + ledger)
