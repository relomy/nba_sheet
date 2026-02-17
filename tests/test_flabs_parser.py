from nba_sheet.services.implementations.fantasylabs.FlabsParser import FlabsParser


def test_flabs_parser_read_csv_bytes_and_parse() -> None:
    csv_bytes = b"PlayerName,Team,Opp,Position,Minutes,FantasyPointsDraftKings\nA,AAA,BBB,PG,30,25.5\n"
    rows = FlabsParser.read_csv_bytes(csv_bytes)
    parser = FlabsParser()
    parsed = parser.parse(rows)

    assert "A" in parsed
    assert parsed["A"]["Game"] == "AAA@BBB"
    assert parsed["A"]["Minutes"] == 30.0
    assert parsed["A"]["DK Points"] == 25.5
