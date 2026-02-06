import bot.discord as discord_mod
from bot.botinterface import BotInterface
from dfs_common import discord as common_discord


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


def test_discord_chunk_message_splits() -> None:
    client = discord_mod.Discord("http://example")
    chunks = list(client._chunk_message("a" * 10, limit=5))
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

    client = discord_mod.Discord("http://example")
    client.send_message("hello")
    assert len(calls) == 2


def test_discord_delegates_chunking(monkeypatch):
    def fake_chunk(self, text, limit=1900):
        return [text]

    monkeypatch.setattr(common_discord.WebhookSender, "_chunk_message", fake_chunk)

    client = discord_mod.Discord("http://example")
    assert client._chunk_message("hi", limit=100) == ["hi"]
