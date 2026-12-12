"""Ticket #67: chunked webhook delivery of the ledger."""

from __future__ import annotations

import pytest

from nba_sheet.services import topn_structure_notification_state as topn_state
from tests.lineup_ledger_helpers import (
    ETR,
    assert_delivered,
    attributed_stress_run,
    captured_webhook,
    fallback_chunks,
    notify,
    stress_names,
)
from tests.lineup_notification_helpers import (
    InMemoryTopNNotificationStateStore,
    RecordingSender,
    lineup_entry,
    opto,
)


@pytest.mark.parametrize("cards", [False, True])
def test_long_fallback_reaches_the_webhook_as_complete_bounded_code_blocks(
    monkeypatch: pytest.MonkeyPatch, cards: bool
) -> None:
    sender, payloads = captured_webhook(monkeypatch, statuses=(400,) if cards else ())

    new, _, store = attributed_stress_run(sender, cards=cards)

    # Exact content/order from the pre-fix real-adapter trace, regrouped at the ledger boundary.
    expected = fallback_chunks()
    assert payloads[int(cards) :] == [{"content": text} for text in expected]
    if cards:
        reference = RecordingSender()
        attributed_stress_run(reference)
        assert payloads[0] == {"components": reference.components[0], "flags": 1 << 15}
    assert all(len(text) <= 1900 and text.count("```") % 2 == 0 for text in expected)
    assert_delivered(store, new)


def test_failed_primary_text_keeps_baseline_and_retries_the_complete_primary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sender, payloads = captured_webhook(monkeypatch, statuses=(400, 400))
    topn_store = InMemoryTopNNotificationStateStore()
    new, analysis, store = attributed_stress_run(sender, topn_store=topn_store)
    expected = fallback_chunks()
    assert payloads[1:] == [{"content": text} for text in expected]
    saved = store.load()[ETR]
    assert saved["undelivered"] is True
    assert saved["last_notified_lineup"] != new
    old_names, new_names = stress_names("Old", 8, False), stress_names("New", 8, False)
    assert saved["last_notified_projections"] == {
        key: {"points": 40.0, "minutes": 30.0} for key in old_names + new_names
    }
    assert topn_store.load()["last_sent_topn_snapshot"] == topn_state.normalize_topn_snapshot(analysis)

    retry_sender, retry_payloads = captured_webhook(monkeypatch)
    notify(
        retry_sender,
        new,
        new,
        cards=False,
        store=store,
        analysis=analysis,
        topn_store=topn_store,
        projections=dict.fromkeys(old_names, (-959.9, 129.5)) | dict.fromkeys(new_names, (1039.9, 129.5)),
        required=new_names[:2],
        ignored=old_names[-2:],
    )

    assert retry_payloads == [{"content": expected[0]}]
    assert_delivered(store, new)
    assert store.load()[ETR]["last_notified_projections"] == {
        key: {"points": -959.9, "minutes": 129.5} for key in old_names
    } | {key: {"points": 1039.9, "minutes": 129.5} for key in new_names}


def test_rate_limited_chunk_uses_the_existing_adapter_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    sender, payloads = captured_webhook(monkeypatch, statuses=(204, 429, 204))

    new, _, store = attributed_stress_run(sender, cards=False)

    expected = fallback_chunks()
    assert payloads == [{"content": text} for text in [expected[0], expected[1], expected[1]]]
    assert_delivered(store, new)


def test_oversized_required_players_block_is_reopened_without_losing_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    sender, payloads = captured_webhook(monkeypatch)
    old = opto(ETR, [lineup_entry(ETR, "Old", "PG", 40.0)])
    new = opto(ETR, [lineup_entry(ETR, "New", "PG", 42.0)])
    required = [f"Required{index:03d}abcdefghijklmnopqrs" for index in range(80)]

    store = notify(sender, old, new, cards=False, required=required)

    contents = [payload["content"] for payload in payloads]
    assert all(len(text) <= 1900 and text.count("```") % 2 == 0 for text in contents)
    required_rows = [
        line
        for text in contents
        for block in text.split("```text\n")[1:]
        for line in block.split("```", 1)[0].splitlines()
    ]
    assert required_rows == required
    assert sum(text.count("Required players:") for text in contents) == 1
    assert_delivered(store, new)


def test_failed_later_chunk_of_a_multi_chunk_primary_is_retried_complete(monkeypatch: pytest.MonkeyPatch) -> None:
    old = opto(ETR, [lineup_entry(ETR, "Old", "PG", 40.0)])
    new = opto(ETR, [lineup_entry(ETR, "New", "PG", 42.0)])
    required = [f"Required{index:03d}abcdefghijklmnopqrs" for index in range(80)]
    sender, payloads = captured_webhook(monkeypatch, statuses=(204, 400))

    store = notify(sender, old, new, cards=False, required=required)

    first_run = [payload["content"] for payload in payloads]
    assert len(first_run) >= 2
    assert store.load()[ETR]["undelivered"] is True
    assert store.load()[ETR]["last_notified_lineup"] != new

    retry_sender, retry_payloads = captured_webhook(monkeypatch)
    notify(retry_sender, new, new, cards=False, store=store, required=required)

    assert [payload["content"] for payload in retry_payloads][: len(first_run)] == first_run
    assert_delivered(store, new)
