from nba_sheet.services.implementations.etr.filters import filter_and_collapse


def test_filter_and_collapse_handles_missing_headers() -> None:
    header = ["Name", "DK Points", "site", "isDefault"]
    rows = [
        ["Player A", "10", "DK", "True"],
        ["Player A", "12", "DK", "True"],
    ]
    result = filter_and_collapse(header, rows)
    assert result[0] == header
    assert len(result) == 2
    assert result[1][0] == "Player A"


def test_filter_and_collapse_maps_fpts_to_dk_points() -> None:
    header = ["Name", "fpts", "DK Points", "site", "isDefault"]
    rows = [["Player A", "22.5", "", "DK", "True"]]
    result = filter_and_collapse(header, rows)
    assert result[1][header.index("DK Points")] == "22.5"


def test_filter_and_collapse_filters_slate() -> None:
    header = ["Name", "Slate", "site", "isDefault", "DK Points"]
    rows = [
        ["Player A", "MAIN", "DK", "True", "10"],
        ["Player B", "OTHER", "DK", "True", "12"],
    ]
    result = filter_and_collapse(header, rows)
    names = {r[0] for r in result[1:]}
    assert "Player A" in names
    assert "Player B" not in names
