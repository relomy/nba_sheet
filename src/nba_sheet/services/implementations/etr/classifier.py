"""Classify an ETR page into a failure category (or usable). Pure over page text and one header."""

from __future__ import annotations

from enum import StrEnum


class EtrPageCategory(StrEnum):
    ACCOUNT_BLOCKED = "account_blocked"
    CLOUDFLARE_CHALLENGE = "cloudflare_challenge"
    SIGN_IN_REQUIRED = "sign_in_required"
    UNUSABLE_PROJECTIONS = "unusable_projections"
    USABLE = "usable"


ERROR_CATEGORY = "error"  # an unclassifiable exception rather than a page

_BLOCK_MARKER = "unusually high activity on this account"
_CLOUDFLARE_MARKERS = ("just a moment", "turnstile")
_SIGN_IN_MARKER = "wp-login"


def classify_etr_page(text: str, cf_mitigated: str | None = None, *, has_usable_rows: bool = False) -> EtrPageCategory:
    """Precedence: account blocked, challenge header, usable rows, challenge text, sign-in required, unusable.

    A page that parses to usable rows is not a challenge, whatever widgets its text mentions.
    """
    lowered = text.lower()
    if _BLOCK_MARKER in lowered:
        return EtrPageCategory.ACCOUNT_BLOCKED
    if cf_mitigated == "challenge":
        return EtrPageCategory.CLOUDFLARE_CHALLENGE
    if has_usable_rows:
        return EtrPageCategory.USABLE
    if any(marker in lowered for marker in _CLOUDFLARE_MARKERS):
        return EtrPageCategory.CLOUDFLARE_CHALLENGE
    if _SIGN_IN_MARKER in lowered:
        return EtrPageCategory.SIGN_IN_REQUIRED
    return EtrPageCategory.UNUSABLE_PROJECTIONS
