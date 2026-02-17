from nba_sheet.services.projections.parsing import (
    normalize_salary_str,
    parse_metric,
    parse_salary_int_optional,
    parse_salary_int_required,
)


def test_normalize_salary_str_handles_null_like_values():
    assert normalize_salary_str(None) == "0"
    assert normalize_salary_str("") == "0"
    assert normalize_salary_str("None") == "0"
    assert normalize_salary_str("null") == "0"
    assert normalize_salary_str("NULL") == "0"
    assert normalize_salary_str("5000") == "5000"


def test_parse_salary_int_optional_common_inputs():
    assert parse_salary_int_optional("5000") == 5000
    assert parse_salary_int_optional("5,000") == 5000
    assert parse_salary_int_optional(5000) == 5000
    assert parse_salary_int_optional("") == 0
    assert parse_salary_int_optional(None) == 0
    assert parse_salary_int_optional("N/A") == 0


def test_parse_salary_int_required_common_inputs():
    assert parse_salary_int_required("5000") == 5000
    assert parse_salary_int_required("5,000") == 5000
    assert parse_salary_int_required("") == 0


def test_parse_metric_common_inputs():
    assert parse_metric("12.5") == 12.5
    assert parse_metric("12.5%") == 0.125
    assert parse_metric("N/A", default=1.0) == 1.0
    assert parse_metric(None, default=2.0) == 2.0
