"""Ticket #67: attributed numeric stress in the ledger."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.lineup_ledger_helpers import (
    ETR,
    _assert_delivered,
    _assert_stress_attribution,
    _attributed_stress_run,
    _block,
    _notify,
    _seed_topn,
    _temp_topn_state_file,  # noqa: F401
    _texts,
)
from tests.lineup_notification_helpers import (
    RecordingSender,
)


@pytest.mark.parametrize("swaps", range(9))
def test_attributed_numeric_extremes_and_every_swap_move_mix_fit_with_unchanged_maximum_topn(swaps: int) -> None:
    sender = RecordingSender()
    new, analysis, store = _attributed_stress_run(sender, swaps=swaps)
    [[primary, topn]] = sender.components
    contents = _texts(primary)
    ledger = contents[-2]
    _assert_stress_attribution(ledger, swaps)
    _assert_stress_moves(ledger, swaps)
    assert ("Why:" in "\n".join(contents)) == (swaps == 0)
    _assert_delivered(store, new)
    # Identical public standalone Top-N output proves primary packing cannot trim it.
    standalone = RecordingSender()
    _seed_topn()
    _notify(standalone, new, new, analysis=analysis)
    assert standalone.components == [[topn]]


def test_maximum_attributed_rebuild_retries_without_advancing_its_projection_baseline() -> None:
    sender = RecordingSender(fail_on_calls=(1, 2, 3))
    new, _, store = _attributed_stress_run(sender)
    saved = store.load()[ETR]
    assert saved["undelivered"] is True
    assert saved["last_notified_lineup"] != new
    assert saved["last_notified_projections"] == {
        f"{prefix}{index}abcdefghijklmnopqrstuvwxyzab": {"points": 40.0, "minutes": 30.0}
        for prefix in ["Old", "New"]
        for index in range(8)
    }
    retry = RecordingSender()
    _attributed_stress_run(retry, store=store)
    assert retry.components == sender.failed_components
    [[primary, _]] = retry.components
    ledger = _texts(primary)[-2]
    _assert_stress_attribution(ledger, 8)
    expected = json.loads((Path(__file__).parent / "fixtures/lineup_ledger_fallback.json").read_text())
    # A failure in the first text chunk stops that primary; Top-N still attempts its own delivery.
    assert sender.failed_messages == [expected[0], expected[2]]
    _assert_delivered(store, new)


def _assert_stress_moves(ledger: str, swaps: int) -> None:
    old_indices = list(range(8 - swaps)) if swaps else [1, 2, 3, 4, 5, 6, 7, 0]
    slots = ["PG", "SG", "SF", "PF", "C", "G", "F", "UT"]
    assert [line for line in ledger.splitlines() if " → " in line] == [
        ("↻ MOVE " if index == 0 else "       ")
        + f"Old{old_index}abcdefghijklmnopqr… {slots[old_index]} → {slots[index + swaps]}"
        for index, old_index in enumerate(old_indices)
    ]


@pytest.mark.parametrize("delivery", ["text", "fallback"])
def test_maximum_numeric_attribution_keeps_primary_and_topn_text_on_delivery(delivery: str) -> None:
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())
    new, analysis, store = _attributed_stress_run(sender, cards=delivery != "text")
    primary_head, primary_tail, topn = sender.messages
    primary = primary_head + "\n" + primary_tail
    ledger = primary.split("───\n", 1)[1].split("Required players:", 1)[0].rstrip()
    _assert_stress_attribution(ledger, 8)
    _assert_delivered(store, new)
    standalone = RecordingSender()
    _seed_topn()
    _notify(standalone, new, new, analysis=analysis, cards=False)
    assert standalone.messages == [topn]


@pytest.mark.parametrize("delivery", ["card", "text", "fallback"])
def test_oversized_unicode_names_keep_attributed_deltas_with_maximum_topn(delivery: str) -> None:
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())
    new, _, store = _attributed_stress_run(sender, cards=delivery != "text", wide=True)
    if delivery == "card":
        [[primary, _]] = sender.components
        ledger = _block(_texts(primary), "```diff\n+ IN")
    else:
        ledger = sender.messages[0].split("───\n", 1)[1].split("Required players:", 1)[0].rstrip()
    lines = ledger.splitlines()
    assert [line for line in lines if line.startswith("+ IN  New")][2:] == [
        f"+ IN  New{index}界界界界界界界界界界界界界…" for index in range(2, 8)
    ]
    assert [line for line in lines if line.startswith("- OUT Old")][2:] == [
        f"- OUT Old{index}界界界界界界界界界界界界界…" for index in range(2, 8)
    ]
    assert [line for line in lines if line.startswith("+     New")][2:] == [
        f"+     New{index}界界界界… +999.9 (+99.5 min)" for index in range(2, 8)
    ]
    assert [line for line in lines if line.startswith("-     Old")][2:] == [
        f"-     Old{index}界界界界… −999.9 (+99.5 min)" for index in range(2, 8)
    ]
    _assert_delivered(store, new)
