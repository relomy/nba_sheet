from __future__ import annotations

from typing import Any, Optional

from services.projections.parsing import parse_metric, parse_salary_int_optional


def get_name(player_key: str, projection: dict) -> str:
    name = projection.get("Name")
    if name:
        return str(name)
    return str(player_key)


def get_team(projection: dict) -> str:
    return str(projection.get("Team", "") or "")


def get_position(projection: dict) -> str:
    return str(projection.get("DK Position", "") or "")


def get_salary_int(projection: dict) -> int:
    return parse_salary_int_optional(projection.get("DK Salary", "0"))


def get_metric_float(projection: dict, metric_key: str, default: float = 0.0) -> float:
    return parse_metric(projection.get(metric_key, default), default=default)
