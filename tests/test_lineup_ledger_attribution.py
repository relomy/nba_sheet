"""Ticket #67: attributed numeric stress in the ledger."""

from __future__ import annotations

import pytest

from tests.lineup_ledger_helpers import (
    ETR,
    _temp_topn_state_file,  # noqa: F401 - autouse fixture; removing this import drops state-file isolation
    assert_delivered,
    assert_stress_attribution,
    attributed_stress_run,
    block_starting,
    card_texts,
    fallback_chunks,
    notify,
    seed_topn,
)
from tests.lineup_notification_helpers import (
    RecordingSender,
)


@pytest.mark.parametrize("swaps", range(9))
def test_attributed_numeric_extremes_and_every_swap_move_mix_fit_with_unchanged_maximum_topn(swaps: int) -> None:
    sender = RecordingSender()
    new, analysis, store = attributed_stress_run(sender, swaps=swaps)
    [[primary, topn]] = sender.components
    contents = card_texts(primary)
    ledger = contents[-2]
    assert_stress_attribution(ledger, swaps)
    _assert_stress_moves(ledger, swaps)
    assert ("Why:" in "\n".join(contents)) == (swaps == 0)
    assert_delivered(store, new)
    # Identical public standalone Top-N output proves primary packing cannot trim it.
    standalone = RecordingSender()
    seed_topn()
    notify(standalone, new, new, analysis=analysis)
    assert standalone.components == [[topn]]


def test_maximum_attributed_rebuild_retries_without_advancing_its_projection_baseline() -> None:
    sender = RecordingSender(fail_on_calls=(1, 2, 3))
    new, _, store = attributed_stress_run(sender)
    saved = store.load()[ETR]
    assert saved["undelivered"] is True
    assert saved["last_notified_lineup"] != new
    assert saved["last_notified_projections"] == {
        f"{prefix}{index}abcdefghijklmnopqrstuvwxyzab": {"points": 40.0, "minutes": 30.0}
        for prefix in ["Old", "New"]
        for index in range(8)
    }
    retry = RecordingSender()
    attributed_stress_run(retry, store=store)
    assert retry.components == sender.failed_components
    [[primary, _]] = retry.components
    ledger = card_texts(primary)[-2]
    assert_stress_attribution(ledger, 8)
    expected = fallback_chunks()
    # A failure in the first text chunk stops that primary; Top-N still attempts its own delivery.
    assert sender.failed_messages == [expected[0], expected[2]]
    assert_delivered(store, new)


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
    new, analysis, store = attributed_stress_run(sender, cards=delivery != "text")
    primary_head, primary_tail, topn = sender.messages
    primary = primary_head + "\n" + primary_tail
    ledger = primary.split("───\n", 1)[1].split("Required players:", 1)[0].rstrip()
    assert_stress_attribution(ledger, 8)
    assert_delivered(store, new)
    standalone = RecordingSender()
    seed_topn()
    notify(standalone, new, new, analysis=analysis, cards=False)
    assert standalone.messages == [topn]


@pytest.mark.parametrize("delivery", ["card", "text", "fallback"])
def test_oversized_unicode_names_keep_attributed_deltas_with_maximum_topn(delivery: str) -> None:
    sender = RecordingSender(fail_on_calls=(1,) if delivery == "fallback" else ())
    new, _, store = attributed_stress_run(sender, cards=delivery != "text", wide=True)
    if delivery == "card":
        [[primary, _]] = sender.components
        ledger = block_starting(card_texts(primary), "```diff\n+ IN")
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
    assert_delivered(store, new)
