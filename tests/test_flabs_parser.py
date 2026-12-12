from nba_sheet.services.implementations.fantasylabs.flabs_parser import FlabsParser


def test_flabs_parser_read_csv_bytes_and_parse() -> None:
    csv_bytes = b"PlayerName,Team,Opp,Position,Minutes,FantasyPointsDraftKings\nA,AAA,BBB,PG,30,25.5\n"
    rows = FlabsParser.read_csv_bytes(csv_bytes)
    parser = FlabsParser()
    parsed = parser.parse(rows)

    assert "A" in parsed
    assert parsed["A"]["Game"] == "AAA@BBB"
    assert parsed["A"]["Minutes"] == 30.0
    assert parsed["A"]["DK Points"] == 25.5


def test_flabs_parser_leaves_unprovided_fields_none() -> None:
    csv_bytes = b"PlayerName,Team,Opp,Position,Minutes,FantasyPointsDraftKings\nA,AAA,BBB,PG,30,25.5\n"
    parsed = FlabsParser().parse(FlabsParser.read_csv_bytes(csv_bytes))

    record = parsed["A"]
    assert record["DK Salary"] is None
    assert record["DK Ceiling"] is None
    assert record["DK Own"] is None
    assert record["Tipoff (ET)"] is None
