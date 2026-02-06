from dfs_common.discord import WebhookSender

from .botinterface import BotInterface


class Discord(BotInterface):
    def __init__(self, webhook):
        self._sender = WebhookSender(webhook, chunk_messages=True)

    def _chunk_message(self, text: str, limit: int = 1900):
        return list(self._sender._chunk_message(text, limit=limit))

    def old_send_message(self, message):
        self._sender.send_message(message)

    def send_message(self, message):
        self._sender.send_message(message)
