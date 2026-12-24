"""Classify an ETR page into a failure category (or usable). Pure over page text and one header."""

from __future__ import annotations

from enum import StrEnum
from urllib.parse import urlsplit


class EtrPageCategory(StrEnum):
    ACCOUNT_BLOCKED = "account_blocked"
    RATE_LIMITED = "rate_limited"
    LOCKED_OUT = "locked_out"
    RESPONSE_UNINSPECTABLE = "response_uninspectable"
    CLOUDFLARE_CHALLENGE = "cloudflare_challenge"
    SIGN_IN_REQUIRED = "sign_in_required"
    SIGN_IN_CAPPED = "sign_in_capped"
    UNUSABLE_PROJECTIONS = "unusable_projections"
    USABLE = "usable"


ERROR_CATEGORY = "error"  # an unclassifiable exception rather than a page

_BLOCK_MARKER = "unusually high activity on this account"
_LOCKOUT_MARKERS = ("you are temporarily locked out", "you have been temporarily locked out")
_CLOUDFLARE_MARKERS = ("just a moment", "turnstile")
_SIGN_IN_MARKER = "wp-login"

TERMINAL_CATEGORIES = frozenset(
    {
        EtrPageCategory.ACCOUNT_BLOCKED,
        EtrPageCategory.RATE_LIMITED,
        EtrPageCategory.LOCKED_OUT,
        EtrPageCategory.RESPONSE_UNINSPECTABLE,
    }
)


def is_etr_url(url: str) -> bool:
    return urlsplit(url).hostname in {"establishtherun.com", "www.establishtherun.com"}


def _is_account_blocked(text: str) -> bool:
    return _BLOCK_MARKER in text.lower()


def _is_locked_out(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _LOCKOUT_MARKERS)


def terminal_category(status: int, text: str) -> EtrPageCategory | None:
    if status == 429:
        return EtrPageCategory.RATE_LIMITED
    if _is_account_blocked(text):
        return EtrPageCategory.ACCOUNT_BLOCKED
    if _is_locked_out(text):
        return EtrPageCategory.LOCKED_OUT
    return None


def classify_etr_page(text: str, cf_mitigated: str | None = None, *, has_usable_rows: bool = False) -> EtrPageCategory:
    """Precedence: account blocked, locked out, challenge header, usable rows, challenge text, sign-in required, unusable.

    A page that parses to usable rows is not a challenge, whatever widgets its text mentions.
    """
    lowered = text.lower()
    if block := terminal_category(200, text):
        return block
    if cf_mitigated == "challenge":
        return EtrPageCategory.CLOUDFLARE_CHALLENGE
    if has_usable_rows:
        return EtrPageCategory.USABLE
    if any(marker in lowered for marker in _CLOUDFLARE_MARKERS):
        return EtrPageCategory.CLOUDFLARE_CHALLENGE
    if _SIGN_IN_MARKER in lowered:
        return EtrPageCategory.SIGN_IN_REQUIRED
    return EtrPageCategory.UNUSABLE_PROJECTIONS
