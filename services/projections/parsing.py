from __future__ import annotations

from typing import Any, Optional

from utils import to_float


def parse_metric(value: Any, default: float = 0.0) -> float:
    return to_float(value, default=default)


def normalize_salary_str(value: Any, default: str = "0") -> str:
    if value in (None, "", "None", "null"):
        return default
    if isinstance(value, str) and value.strip().lower() in ("none", "null"):
        return default
    return str(value)


def parse_salary_int_optional(value: Any, default: int = 0) -> int:
    if not value:
        return default
    if isinstance(value, str) and value.strip().lower() in ("none", "null"):
        return default
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return default


def parse_salary_int_required(value: str) -> int:
    s = value.replace(",", "")
    return int(s) if s else 0
