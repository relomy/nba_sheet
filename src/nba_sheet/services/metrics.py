"""The Metrics (ETR, FL, Averaged), each defined once.

A Metric's key doubles as its notify_lineups config key and its persisted notification state key,
so the key strings must never change. A Projection field is the projection-table column a Metric
scores players on; it is not a Metric itself.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class Metric:
    key: str
    display_name: str
    projection_field: Literal["DK Points", "Avg DK Points"]
    notify_default: bool


ETR = Metric(key="ETR DK Points", display_name="ETR", projection_field="DK Points", notify_default=True)
FL = Metric(key="FL DK Points", display_name="FL", projection_field="DK Points", notify_default=False)
AVERAGED = Metric(
    key="Averaged DK Points",
    display_name="ETR/FL Averaged",
    projection_field="Avg DK Points",
    notify_default=True,
)

METRICS: tuple[Metric, ...] = (ETR, FL, AVERAGED)


def default_notify_lineups() -> dict[str, bool]:
    """Per-Metric notify settings used when the config has no notify_lineups."""
    return {metric.key: metric.notify_default for metric in METRICS}


def display_name_for_key(key: str) -> str:
    """The Metric's display name, or the key itself for an unknown Metric."""
    return next((metric.display_name for metric in METRICS if metric.key == key), key)
