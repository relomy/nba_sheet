from nba_sheet.services.discord_notification_builder import (
    NotificationSection,
    render_full_block_discord_notification,
    render_sectioned_discord_notification,
)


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
