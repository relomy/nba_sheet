import pytest

from nba_sheet.services.implementations.etr.classifier import EtrPageCategory, classify_etr_page

BLOCK = "We've noticed unusually high activity on this account. Please try again later."


@pytest.mark.parametrize(
    ("text", "header", "has_rows", "expected"),
    [
        (f"<p>{BLOCK}</p>", None, False, EtrPageCategory.ACCOUNT_BLOCKED),
        (f"<p>{BLOCK.replace(chr(39), chr(0x2019))}</p>", None, False, EtrPageCategory.ACCOUNT_BLOCKED),
        ("<p>UNUSUALLY HIGH ACTIVITY ON THIS ACCOUNT</p>", None, False, EtrPageCategory.ACCOUNT_BLOCKED),
        ("<p>whatever</p>", "challenge", False, EtrPageCategory.CLOUDFLARE_CHALLENGE),
        ("<title>Just a moment...</title>", None, False, EtrPageCategory.CLOUDFLARE_CHALLENGE),
        ("<div class='cf-turnstile'></div>", None, False, EtrPageCategory.CLOUDFLARE_CHALLENGE),
        ("<form action='/wp-login.php'></form>", None, False, EtrPageCategory.SIGN_IN_REQUIRED),
        ("<p>nothing useful</p>", None, False, EtrPageCategory.UNUSABLE_PROJECTIONS),
        ("", None, False, EtrPageCategory.UNUSABLE_PROJECTIONS),
        ("<p>nothing useful</p>", "other", False, EtrPageCategory.UNUSABLE_PROJECTIONS),
        ("<p>players</p>", None, True, EtrPageCategory.USABLE),
        # a page with usable rows is not a challenge just because its text mentions a challenge widget
        ("<div class='cf-turnstile'></div>", None, True, EtrPageCategory.USABLE),
        ("<title>Just a moment...</title>", None, True, EtrPageCategory.USABLE),
        # precedence: blocked > cloudflare > sign-in > unusable
        (f"{BLOCK} just a moment wp-login", None, False, EtrPageCategory.ACCOUNT_BLOCKED),
        (f"{BLOCK}", "challenge", True, EtrPageCategory.ACCOUNT_BLOCKED),
        ("just a moment wp-login", None, False, EtrPageCategory.CLOUDFLARE_CHALLENGE),
        ("wp-login", "challenge", True, EtrPageCategory.CLOUDFLARE_CHALLENGE),
        ("wp-login", None, False, EtrPageCategory.SIGN_IN_REQUIRED),
    ],
)
def test_classify_etr_page(text, header, has_rows, expected):
    assert classify_etr_page(text, header, has_usable_rows=has_rows) is expected


def test_category_values_are_greppable_names():
    assert [c.value for c in EtrPageCategory] == [
        "account_blocked",
        "rate_limited",
        "locked_out",
        "response_uninspectable",
        "cloudflare_challenge",
        "sign_in_required",
        "sign_in_capped",
        "unusable_projections",
        "usable",
    ]
