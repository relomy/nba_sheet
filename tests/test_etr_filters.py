from nba_sheet.services.implementations.etr.filters import filter_and_collapse

HEADER = [
    "Name",
    "Team",
    "Slate",
    "site",
    "isDefault",
    "DK Points",
    "DK Salary",
]
MAIN_ROW = ["Player A", "AAA", "MAIN", "DK", "True", "30", "5000"]
OTHER_ROW = ["Player B", "BBB", "OTHER", "DK", "True", "28", "4800"]


def test_filter_slates_true_excludes_other() -> None:
    rows = filter_and_collapse(HEADER, [MAIN_ROW, OTHER_ROW])
    names = {r[0] for r in rows[1:]}
    assert "Player A" in names
    assert "Player B" not in names


def test_filter_slates_false_includes_other() -> None:
    rows = filter_and_collapse(HEADER, [MAIN_ROW, OTHER_ROW], filter_slates=False)
    names = {r[0] for r in rows[1:]}
    assert "Player A" in names
    assert "Player B" in names
