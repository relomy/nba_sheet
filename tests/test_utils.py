from nba_sheet.utils import to_float, to_int


def test_to_float_handles_common_formats() -> None:
    assert to_float("12.5") == 12.5
    assert to_float("1,234.5") == 1234.5
    assert to_float("$7,200") == 7200.0
    assert to_float("12.5%") == 0.125
    assert to_float("12.%") == 0.12


def test_to_float_handles_empty_and_invalid() -> None:
    assert to_float(None) == 0.0
    assert to_float("") == 0.0
    assert to_float("—") == 0.0
    assert to_float("NA") == 0.0
    assert to_float("bad", default=1.5) == 1.5


def test_to_int_handles_common_formats() -> None:
    assert to_int("7200") == 7200
    assert to_int("7,200") == 7200
    assert to_int("$7,200") == 7200
    assert to_int("7200.0") == 7200


def test_to_int_handles_empty_and_invalid() -> None:
    assert to_int(None) == 0
    assert to_int("null") == 0
    assert to_int("bad", default=3) == 3
