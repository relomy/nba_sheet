"""Shared fakes for the snapshot uploader tests."""

from __future__ import annotations

SETTINGS = {
    "R2_BUCKET": "test-bucket",
    "R2_ACCOUNT_ID": "test-account",
    "R2_ACCESS_KEY_ID": "test-key-id",
    "R2_SECRET_ACCESS_KEY": "test-secret",
}


class FakeClient:
    def __init__(self):
        self.puts = []

    def put_object(self, **kwargs):
        self.puts.append(kwargs)


def no_schedule(*_) -> None:
    """A ``load_schedule`` fake for ``run_cli``: no kickoff times, and no network."""
