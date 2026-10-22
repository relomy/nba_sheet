import pytest

from nba_sheet.services.discord_notification_builder import (
    MOBILE_LINE_WIDTH,
    NotificationSection,
    render_full_block_discord_notification,
    render_sectioned_discord_notification,
)
from tests.lineup_notification_helpers import assert_code_block_lines_fit_budget


def test_render_sectioned_notification_sanitizes_trailing_spaces_and_only_fences_marked_sections() -> None:
    sections = [
        NotificationSection(title="Summary ````  ", lines=["alpha ````beta````  ", "plain line  ", ""]),
        NotificationSection(title="Details ````  ", lines=["line one  ", "line two"], fenced=True),
    ]

    rendered = render_sectioned_discord_notification(sections)

    assert rendered.splitlines() == [
        "Summary `\u200b`\u200b`\u200b`",
        "alpha `\u200b`\u200b`\u200b`beta`\u200b`\u200b`\u200b`",
        "plain line",
        "",
        "Details `\u200b`\u200b`\u200b`",
        "```text",
        "line one",
        "line two",
        "```",
    ]
    assert rendered.count("```") == 2
    assert "````" not in rendered


def test_render_full_block_notification_uses_one_outer_text_fence_and_sanitizes_content() -> None:
    sections = [
        NotificationSection(title="Summary ````  ", lines=["alpha ````beta`````  ", "plain line  "]),
        NotificationSection(title="Details ````  ", lines=["line one  ", "line two"]),
    ]

    rendered = render_full_block_discord_notification(sections)

    assert rendered.count("```") == 2
    assert rendered.startswith("```text\n")
    assert rendered.endswith("\n```")
    assert rendered.splitlines() == [
        "```text",
        "Summary `\u200b`\u200b`\u200b`",
        "alpha `\u200b`\u200b`\u200b`beta`\u200b`\u200b`\u200b`\u200b`",
        "plain line",
        "",
        "Details `\u200b`\u200b`\u200b`",
        "line one",
        "line two",
        "```",
    ]
    assert "```" not in "".join(rendered.splitlines()[1:-1])


def test_section_can_choose_a_diff_fence_while_others_stay_text() -> None:
    sections = [
        NotificationSection(title="Changes:", lines=["+ A", "- B"], fenced=True, fence_language="diff"),
        NotificationSection(title="Full:", lines=["row"], fenced=True),
    ]

    assert render_sectioned_discord_notification(sections).splitlines() == [
        "Changes:",
        "```diff",
        "+ A",
        "- B",
        "```",
        "Full:",
        "```text",
        "row",
        "```",
    ]


def test_full_block_notification_can_use_a_diff_fence() -> None:
    rendered = render_full_block_discord_notification(
        [NotificationSection(title=None, lines=["+ A", "- B"], fence_language="diff")]
    )

    assert rendered == "```diff\n+ A\n- B\n```"


def test_mobile_line_width_budget_is_checked_against_every_code_block_line() -> None:
    assert MOBILE_LINE_WIDTH == 38
    fits = "x" * MOBILE_LINE_WIDTH
    assert_code_block_lines_fit_budget(f"outside text is not checked {'y' * 60}\n```text\n{fits}\n```")
    with pytest.raises(AssertionError):
        assert_code_block_lines_fit_budget(f"```diff\n{fits}x\n```")
