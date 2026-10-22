import pytest

from nba_sheet.services import lineup_notification_rendering as rendering
from nba_sheet.services.lineup_notification_rendering import build_lineup_table, compact_tipoff, last_name, short_name


@pytest.mark.parametrize("value", [None, "", "invalid"])
def test_compact_tipoff_marks_unavailable_values(value: str | None) -> None:
    assert compact_tipoff(value) == "?"


def test_build_lineup_table_formats_tipoff_and_marks_invalid_values() -> None:
    lineup = [
        {
            "Name": "Player One",
            "Position": "PG",
            "Team": "LAL",
            "Salary": 5000,
            "ETR DK Points": 30.0,
            "Tipoff (ET)": "2026-03-01 19:30",
        },
        {
            "Name": "Player Two",
            "Position": "UTIL",
            "Team": "BOS",
            "Salary": 5100,
            "ETR DK Points": 28.0,
            "Tipoff (ET)": "invalid",
        },
    ]

    lines = build_lineup_table(lineup, "ETR DK Points", ["PG", "UTIL"])

    assert lines[0] == "PS  PLAYER  TM   TIP    SAL   PTS"
    assert "PG  P. One  LAL  730p  5000  30.0" in lines
    assert "UT  P. Two  BOS  ?     5100  28.0" in lines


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
