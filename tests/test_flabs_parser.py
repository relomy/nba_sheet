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


def test_flabs_parser_leaves_unprovided_fields_none() -> None:
    csv_bytes = b"PlayerName,Team,Opp,Position,Minutes,FantasyPointsDraftKings\nA,AAA,BBB,PG,30,25.5\n"
    parsed = FlabsParser().parse(FlabsParser.read_csv_bytes(csv_bytes))

    record = parsed["A"]
    assert record["DK Salary"] is None
    assert record["DK Ceiling"] is None
    assert record["DK Own"] is None
    assert record["Tipoff (ET)"] is None


def test_write_etr_sheet_skips_record_with_missing_salary() -> None:
    from unittest.mock import MagicMock

    from nba_sheet.services.projections_pipeline import write_etr_sheet
    from nba_sheet.services.types import ProjectionTable

    table: ProjectionTable = {
        "A": {"Team": "AAA", "DK Position": "PG", "DK Salary": None, "Minutes": 30.0, "DK Points": 25.5},
        "B": {"Team": "BBB", "DK Position": "SG", "DK Salary": "5,000", "DK Own": None, "Tipoff (ET)": None},
    }
    sheet = MagicMock()

    write_etr_sheet(sheet, table, True, False, False)

    written = sheet.write_values_to_sheet_range.call_args.args[0]
    assert [row[1] for row in written[1:]] == ["B"]
