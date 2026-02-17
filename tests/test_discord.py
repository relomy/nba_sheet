from dfs_common import discord as common_discord

import nba_sheet.cli.main as main_mod
from nba_sheet.bot.botinterface import BotInterface


class _Resp:
    def __init__(self, status_code=200, headers=None, text="ok"):
        self.status_code = status_code
        self.headers = headers or {}
        self.text = text

    def json(self):
        return {"retry_after": 0.0}


def test_botinterface_send_handles_error():
    class Dummy(BotInterface):
        def __init__(self):
            super().__init__("x")
            self.messages = []

        def send_message(self, message):
            self.messages.append(message)

    def boom():
        raise ValueError("fail")

    bot = Dummy()
    bot.send(boom)
    assert "error" in bot.messages[0].lower()


def test_main_exposes_webhook_sender():
    assert main_mod.WebhookSender is common_discord.WebhookSender


def test_discord_chunk_message_splits() -> None:
    sender = common_discord.WebhookSender("http://example", chunk_messages=True)
    chunks = list(sender._chunk_message("a" * 10, limit=5))
    assert chunks == ["aaaaa", "aaaaa"]


def test_discord_send_message_rate_limit(monkeypatch):
    calls = []

    def fake_post(*args, **kwargs):
        calls.append((args, kwargs))
        if len(calls) == 1:
            return _Resp(status_code=429, headers={"Retry-After": "0"})
        return _Resp(status_code=200)

    monkeypatch.setattr(common_discord.requests, "post", fake_post)
    monkeypatch.setattr(common_discord.time, "sleep", lambda *_: None)

    sender = common_discord.WebhookSender("http://example", chunk_messages=True)
    sender.send_message("hello")
    assert len(calls) == 2
