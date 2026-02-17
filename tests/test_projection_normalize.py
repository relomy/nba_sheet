from nba_sheet.services.projections.normalize import (
    get_metric_float,
    get_name,
    get_position,
    get_salary_int,
    get_team,
)


def test_get_name_prefers_projection_name():
    proj = {"Name": "Player A"}
    assert get_name("KeyName", proj) == "Player A"


def test_get_name_falls_back_to_key():
    proj = {}
    assert get_name("KeyName", proj) == "KeyName"


def test_get_team_and_position_missing():
    proj = {"Team": None, "DK Position": None}
    assert get_team(proj) == ""
    assert get_position(proj) == ""


def test_get_salary_int_handles_missing_and_commas():
    assert get_salary_int({"DK Salary": "5,000"}) == 5000
    assert get_salary_int({"DK Salary": ""}) == 0
    assert get_salary_int({}) == 0


def test_get_metric_float_handles_missing_and_percent():
    assert get_metric_float({"DK Points": "12.5%"}, "DK Points") == 0.125
    assert get_metric_float({}, "DK Points", default=1.5) == 1.5
