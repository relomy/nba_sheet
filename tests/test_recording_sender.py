"""The test sender fake's checks on Components V2 payloads: width budget and Discord's limits."""

from __future__ import annotations

import pytest
from dfs_common.discord import WebhookSendError

from tests.lineup_notification_helpers import RecordingSender


def _container(*components: dict) -> list[dict]:
    return [{"type": 17, "components": list(components)}]


def test_send_components_rejects_a_fenced_line_wider_than_the_mobile_budget() -> None:
    wide = "```diff\n+ " + "x" * 37 + "\n```"

    with pytest.raises(AssertionError, match="exceeds 38 columns"):
        RecordingSender().send_components(_container({"type": 10, "content": wide}))


def test_send_components_counts_nested_components_toward_the_limit_of_40() -> None:
    section = {
        "type": 9,
        "components": [{"type": 10, "content": "row"}],
        "accessory": {"type": 11, "media": {"url": "https://example.com/logo.png"}},
    }
    fits = _container(*[section] * 13)  # 1 + 13 * 3 = 40
    sender = RecordingSender()
    sender.send_components(fits)

    with pytest.raises(AssertionError, match="41 components exceed 40"):
        sender.send_components(_container(*[section] * 13, {"type": 14}))
    assert sender.components == [fits]


def test_send_components_rejects_more_than_4000_characters_of_text() -> None:
    with pytest.raises(AssertionError, match="4001 Text Display characters exceed 4000"):
        RecordingSender().send_components(_container({"type": 10, "content": "x" * 4000}, {"type": 10, "content": "y"}))


def test_fail_on_calls_counts_card_and_text_sends_together() -> None:
    sender = RecordingSender(fail_on_calls=(2,))
    sender.send_components(_container({"type": 10, "content": "card"}))

    with pytest.raises(WebhookSendError, match="send 2 failed"):
        sender.send_message("text")
    assert sender.failed_messages == ["text"]
