"""Compatibility shim for legacy logging setup imports."""

from __future__ import annotations

from nba_sheet.logging import configure_logging


def setup_logging(*_args, **_kwargs):
    return configure_logging()
