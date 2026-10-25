"""Ticket #67: maximum-size and full-rebuild ledger messages."""

from __future__ import annotations

from datetime import timedelta

import pytest

from nba_sheet.services.types import EtrTopNAnalysis, LineupResult
from tests.lineup_ledger_helpers import (
    _assert_delivered,
    _block,
    _lineup,
    _notify,
    _seed_topn,
    _table_and_ledger,
    _temp_topn_state_file,  # noqa: F401
    _texts,
    _topn_analysis,
)
from tests.lineup_notification_helpers import (
    FIXED_NOW,
    InMemoryNotificationStateStore,
    RecordingSender,
)


@pytest.mark.parametrize("delivery", ["card", "text", "fallback"])
def test_all_player_rebuild_packs_every_name_and_fits_an_oversized_outgoing_name(delivery: str) -> None:
    old = _lineup(
        [
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijk",
            "OldBravo",
            "OldCharlie",
            "OldDelta",
            "OldEcho",
            "OldFoxtrot",
            "OldGolf",
            "OldHotel",
        ],
        40.0,
    )
    new = _lineup(
        [
            "NewAlphaaaaaaaaa",
            "NewBravooooooooo",
            "NewCharlie",
            "NewDelta",
            "NewEcho",
            "NewFoxtrot",
            "NewGolf",
            "NewHotel",
        ],
        42.0,
    )
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())

    store = _notify(sender, old, new, cards=delivery != "text")

    ledger = (
        "```diff\n"
        "+ IN  NewAlphaaaaaaaaa\n"
        "+ IN  NewBravooooooooo · NewCharlie\n"
        "+ IN  NewDelta · NewEcho · NewFoxtrot\n"
        "+ IN  NewGolf · NewHotel\n"
        "- OUT ABCDEFGHIJKLMNOPQRSTUVWXYZabcde…\n"
        "- OUT OldBravo · OldCharlie · OldDelta\n"
        "- OUT OldEcho · OldFoxtrot · OldGolf\n"
        "- OUT OldHotel\n"
        "```"
    )
    table, sent_ledger = _table_and_ledger(sender)
    assert sent_ledger == ledger
    assert len(sender.failed_components) == (delivery == "fallback")
    assert "POS PLAYER" in table
    assert table.split("- out ", 1)[1] == (
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabc…\n- out OldBravo·OldCharlie·OldDelta\n"
        "- out OldEcho·OldFoxtrot·OldGolf\n- out OldHotel\n```"
    )
    _assert_delivered(store, new)


def _maximum_run(sender: RecordingSender) -> tuple[LineupResult, EtrTopNAnalysis, InMemoryNotificationStateStore]:
    old_names = [f"Old{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)]
    new_names = [f"New{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)]
    old, new = _lineup(old_names, 40.0), _lineup(new_names, 42.0)
    tip = FIXED_NOW + timedelta(hours=1)
    for entry in new["Lineup"]:
        entry.update({"Tipoff (ET)": "2026-03-22 19:00", "TipoffSortKey": str(int(tip.timestamp()))})
    projections = {name: (42.0 if name in new_names else 38.0, 34.0) for name in old_names + new_names}
    analysis = _topn_analysis([20] * 8 + [15] * 8 + [6] * 8)
    _seed_topn()
    store = _notify(
        sender, old, new, analysis=analysis, projections=projections, required=new_names[:2], ignored=old_names[:2]
    )
    return new, analysis, store


@pytest.fixture
def maximum_message() -> tuple[RecordingSender, LineupResult, EtrTopNAnalysis, InMemoryNotificationStateStore]:
    sender = RecordingSender()
    new, analysis, store = _maximum_run(sender)
    return sender, new, analysis, store


def test_full_rebuild_and_maximum_topn_keep_every_roster_member(maximum_message) -> None:
    sender, new, _, store = maximum_message
    [[primary, _]] = sender.components
    ledger = _block(_texts(primary), "```diff\n+ IN")
    assert [line for line in ledger.splitlines() if line.startswith("+ IN")] == [
        f"+ IN  New{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)
    ]
    assert [line for line in ledger.splitlines() if line.startswith("- OUT")] == [
        f"- OUT Old{index}abcdefghijklmnopqrstuvwxyz" for index in range(8)
    ]
    _assert_delivered(store, new)


def test_maximum_combined_primary_preserves_headers_lock_and_player_notes(maximum_message) -> None:
    sender, _, _, _ = maximum_message
    [[primary, _]] = sender.components
    contents = _texts(primary)
    table = _block(contents, "```diff\n  POS")
    assert all(label in table for label in ["POS PLAYER", "TIP", "SAL", "PTS"])
    assert "lock <t:" in contents[0]
    assert "Required players:" in contents[-1]
    assert "Ignored players:" in contents[-1]


def test_maximum_combined_topn_keeps_three_full_tiers_and_seven_movers_unchanged(maximum_message) -> None:
    sender, new, analysis, _ = maximum_message
    [[_, topn]] = sender.components
    assert topn["components"][1]["content"].count("\n+") == 7
    assert "(+1 tied)" in topn["components"][1]["content"]
    # Public standalone delivery is the reference: combining primary must preserve Top-N byte for byte.
    _seed_topn()
    standalone = RecordingSender()
    _notify(standalone, new, new, analysis=analysis)
    assert standalone.components == [[topn]]


def test_maximum_combined_rejection_keeps_primary_ledger_and_topn_fallback(maximum_message) -> None:
    combined, new, analysis, _ = maximum_message
    [[primary, _]] = combined.components
    ledger = _block(_texts(primary), "```diff\n+ IN")
    fallback = RecordingSender(fail_on_calls=(1,))
    _maximum_run(fallback)
    assert fallback.failed_components == combined.components
    assert fallback.messages[0].endswith("\n```\n───")
    assert fallback.messages[1].startswith(ledger + "\nRequired players:")
    assert len(fallback.messages) == 3
    _seed_topn()
    text_only = RecordingSender()
    _notify(text_only, new, new, analysis=analysis, cards=False)
    assert fallback.messages[2:] == text_only.messages
