import pytest

from nba_sheet.services import lineup_notification_rendering as rendering
from nba_sheet.services.lineup_notification_rendering import (
    compact_tipoff,
    display_width,
    last_name,
    short_name,
    truncate_display,
)


@pytest.mark.parametrize("value", [None, "", "invalid"])
def test_compact_tipoff_marks_unavailable_values(value: str | None) -> None:
    assert compact_tipoff(value) == "?"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Kevin Porter Jr.", "Porter"),
        ("Gary Trent Jr", "Trent"),
        ("Jaren Jackson III", "Jackson"),
        ("Bam Adebayo", "Adebayo"),
        ("Nikola Jokic", "Jokic"),
        ("Cher", "Cher"),
    ],
)
def test_last_name_ignores_suffixes(name: str, expected: str) -> None:
    assert last_name(name) == expected


def test_last_name_honours_name_shortcuts_first(tmp_path, monkeypatch) -> None:
    shortcuts = tmp_path / "shortcuts.json"
    shortcuts.write_text('{"Giannis Antetokounmpo": "Greek"}')
    monkeypatch.setenv("NBA_SHEET_NAME_SHORTCUTS_FILE", str(shortcuts))
    rendering._load_name_shortcuts.cache_clear()
    try:
        assert last_name("Giannis Antetokounmpo") == "Greek"
        assert last_name("Bam Adebayo") == "Adebayo"
    finally:
        rendering._load_name_shortcuts.cache_clear()


def test_short_name_keeps_suffix_form() -> None:
    assert short_name("Kevin Porter Jr.") == "K. Porter Jr"


def test_truncate_display_never_exceeds_the_width_for_wide_characters_or_tiny_widths() -> None:
    assert truncate_display("日本語名前", 5) == "日本…"
    assert display_width(truncate_display("日本語名前", 5)) <= 5
    assert truncate_display("Abcdef", 0) == ""
    assert truncate_display("Abcdef", 1) == "…"
