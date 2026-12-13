from nba_sheet.services.implementations.etr.assemble import list_to_dict


def test_list_to_dict_handles_missing_headers_and_truncation() -> None:
    data = [
        ["Name", "", "DK Points"],
        ["Player A", "X", "10", "extra"],
    ]
    result = list_to_dict(data)
    assert "Player A" in result
    assert result["Player A"]["Col2"] == "X"
    assert result["Player A"]["DK Points"] == "10"


def test_list_to_dict_uses_player_fallback() -> None:
    data = [
        ["Player", "Team"],
        ["Player B", "AAA"],
    ]
    result = list_to_dict(data)
    assert "Player B" in result


def test_list_to_dict_pads_short_rows_without_raising() -> None:
    result = list_to_dict([["Name", "Team", "DK Points"], ["Player A", "BOS"]])
    assert result["Player A"] == {"Name": "Player A", "Team": "BOS", "DK Points": ""}
