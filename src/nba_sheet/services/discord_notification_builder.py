from __future__ import annotations

import re
from dataclasses import dataclass

_FENCE = "```"
MOBILE_LINE_WIDTH = 38
_BACKTICK_RUN = re.compile(r"`{3,}")


@dataclass(frozen=True)
class NotificationSection:
    title: str | None
    lines: list[str]
    fenced: bool = False
    fence_language: str = "text"


def _open_fence(language: str | None = None) -> str:
    suffix = (language or "").strip()
    if not suffix:
        return _FENCE
    return f"{_FENCE}{suffix}"


def _close_fence() -> str:
    return _FENCE


def _sanitize_backticks(text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        return "\u200b".join("`" for _ in range(len(match.group(0))))

    return _BACKTICK_RUN.sub(_replace, text)


def _clean_text(value: str) -> str:
    return _sanitize_backticks(value).rstrip()


def _clean_title(title: str | None) -> str | None:
    if title is None:
        return None
    cleaned = _clean_text(title)
    return cleaned if cleaned else None


def _render_section_lines(section: NotificationSection, *, fenced: bool) -> list[str]:
    title = _clean_title(section.title)
    body_lines = [_clean_text(line) for line in section.lines]
    if fenced:
        rendered: list[str] = []
        if title is not None:
            rendered.append(title)
        rendered.append(_open_fence(section.fence_language))
        rendered.extend(body_lines)
        rendered.append(_close_fence())
        return rendered

    rendered = []
    if title is not None:
        rendered.append(title)
    rendered.extend(body_lines)
    return rendered


def render_sectioned_discord_notification(sections: list[NotificationSection]) -> str:
    return "\n".join("\n".join(_render_section_lines(section, fenced=section.fenced)) for section in sections)


def render_full_block_discord_notification(sections: list[NotificationSection]) -> str:
    """One fenced block holding every section; it takes the first section's ``fence_language``."""
    fence_language = sections[0].fence_language if sections else "text"
    rendered_lines: list[str] = []
    for index, section in enumerate(sections):
        if index:
            rendered_lines.append("")
        rendered_lines.extend(_render_section_lines(section, fenced=False))
    body = "\n".join(rendered_lines)
    if body:
        return f"{_open_fence(fence_language)}\n{body}\n{_close_fence()}"
    return f"{_open_fence(fence_language)}\n{_close_fence()}"


__all__ = [
    "MOBILE_LINE_WIDTH",
    "NotificationSection",
    "render_sectioned_discord_notification",
    "render_full_block_discord_notification",
]
