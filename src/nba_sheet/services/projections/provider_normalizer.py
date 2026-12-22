from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from nba_sheet.services.projections.parsing import normalize_salary_str, parse_metric, parse_salary_int_optional
from nba_sheet.services.types import ProjectionRecord, ProjectionTable
from nba_sheet.utils import to_float


def _str_value(value: Any, default: str = "") -> str:
    if value in (None,):
        return default
    if isinstance(value, str):
        return value
    return str(value)


def _own_missing(record: Mapping[str, Any]) -> bool:
    """True when the source gave no usable DK Own, which ``DK Own`` itself reports as 0.

    A percent string is not usable: ``to_float`` reads "57.8%" as 0.578, not 57.8 percentage points.
    """
    own = record.get("DK Own")
    if isinstance(own, str) and own.strip().endswith("%"):
        return True
    return bool(record.get("DK Own Missing")) or to_float(own, default=None) is None


def normalize_projection_record(record: Mapping[str, Any], player_name: str | None = None) -> ProjectionRecord:
    name = _str_value(record.get("Name"), default=player_name or "")
    salary_str = normalize_salary_str(record.get("DK Salary", "0"), default="0")

    normalized: ProjectionRecord = {
        "Name": name,
        "Alias": _str_value(record.get("Alias", "")),
        "Team": _str_value(record.get("Team", "")),
        "Position": _str_value(record.get("Position", record.get("DK Position", ""))),
        "DK Position": _str_value(record.get("DK Position", "")),
        "YPosition": _str_value(record.get("YPosition", "")),
        "DK Salary": salary_str,
        "Salary": parse_salary_int_optional(salary_str),
        "Minutes": parse_metric(record.get("Minutes", 0.0)),
        "DK Points": parse_metric(record.get("DK Points", 0.0)),
        "Avg DK Points": parse_metric(record.get("Avg DK Points", 0.0)),
        "ETR DK Points": parse_metric(record.get("ETR DK Points", 0.0)),
        "FL DK Points": parse_metric(record.get("FL DK Points", 0.0)),
        "DK Ceiling": parse_metric(record.get("DK Ceiling", 0.0)),
        "DK Own": parse_metric(record.get("DK Own", 0.0)),
        "PTS/$1k": parse_metric(record.get("PTS/$1k", 0.0)),
        "Game": _str_value(record.get("Game", "")),
        "Tipoff (ET)": _str_value(record.get("Tipoff (ET)", "")),
        "TipoffUtc": _str_value(record.get("TipoffUtc", "")),
        "TipoffSortKey": _str_value(record.get("TipoffSortKey", "")),
        "site": _str_value(record.get("site", "")),
        "slateId": _str_value(record.get("slateId", "")),
        "DK Own Missing": _own_missing(record),
    }
    return normalized


def normalize_projection_table(table: ProjectionTable) -> ProjectionTable:
    normalized: ProjectionTable = {}
    for key, record in table.items():
        player_name = _str_value(record.get("Name"), default=str(key))
        normalized[player_name] = normalize_projection_record(record, player_name=player_name)
    return normalized
