from __future__ import annotations

from collections.abc import Mapping

from nba_sheet.services.projections.parsing import parse_metric, parse_salary_int_optional


def get_name(player_key: str, projection: Mapping[str, object]) -> str:
    name = projection.get("Name")
    if name:
        return str(name)
    return str(player_key)


def get_team(projection: Mapping[str, object]) -> str:
    return str(projection.get("Team", "") or "")


def get_position(projection: Mapping[str, object]) -> str:
    return str(projection.get("DK Position", "") or "")


def get_salary_int(projection: Mapping[str, object]) -> int:
    return parse_salary_int_optional(projection.get("DK Salary", "0"))


def get_metric_float(projection: Mapping[str, object], metric_key: str, default: float = 0.0) -> float:
    return parse_metric(projection.get(metric_key, default), default=default)
