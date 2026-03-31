from __future__ import annotations

from datetime import datetime
from typing import Any, NotRequired, TypeAlias, TypedDict

ProjectionMetricValue: TypeAlias = str | int | float
ProjectionRecord = TypedDict(
    "ProjectionRecord",
    {
        "Name": str,
        "Alias": str,
        "Team": str,
        "Position": str,
        "DK Position": str,
        "YPosition": str,
        "DK Salary": str,
        "Salary": int,
        "Minutes": ProjectionMetricValue,
        "DK Points": ProjectionMetricValue,
        "Avg DK Points": ProjectionMetricValue,
        "ETR DK Points": ProjectionMetricValue,
        "FL DK Points": ProjectionMetricValue,
        "DK Ceiling": ProjectionMetricValue,
        "DK Own": ProjectionMetricValue,
        "PTS/$1k": ProjectionMetricValue,
        "Game": str,
        "Tipoff (ET)": str,
        "TipoffUtc": str,
        "TipoffSortKey": str,
    },
    total=False,
)
ProjectionTable: TypeAlias = dict[str, ProjectionRecord]
SheetValues: TypeAlias = list[list[Any]]
LineupEntry = TypedDict(
    "LineupEntry",
    {
        "Name": str,
        "Position": str,
        "Team": str,
        "Salary": int,
        "Minutes": float,
        "Eligible": str,
        "Game": str,
        "Tipoff (ET)": str,
        "TipoffUtc": str,
        "TipoffSortKey": str,
        "DK Points": float,
        "ETR DK Points": float,
        "FL DK Points": float,
        "Averaged DK Points": float,
    },
    total=False,
)
LineupResult = TypedDict(
    "LineupResult",
    {
        "Lineup": list[LineupEntry],
        "Total Salary": int,
        "Total DK Points": float,
        "Total ETR DK Points": float,
        "Total FL DK Points": float,
        "Total Averaged DK Points": float,
    },
    total=False,
)


class EtrExposureRow(TypedDict):
    name: str
    team: str
    position: str
    appearances: int
    exposure_pct: float
    avg_points: float


class EtrTopNAnalysis(TypedDict):
    requested_count: int
    found_count: int
    min_lineup_diff: int
    must_have_min_appearances: int
    core_locks: list[str]
    must_haves: list[str]
    strong_pool: list[str]
    exposures: list[EtrExposureRow]
    ranked_lineups: list[LineupResult]
    warning: str | None


OptimalLineups: TypeAlias = dict[str, LineupResult]
StoredLineups: TypeAlias = dict[str, LineupResult]


class MetricNotificationState(TypedDict):
    current_lineup: LineupResult
    last_notified_lineup: LineupResult | None
    pending_bootstrap_notification: bool


NotificationStateByMetric: TypeAlias = dict[str, MetricNotificationState]
TeamTipoffs: TypeAlias = dict[str, datetime]
TeamMatchups: TypeAlias = dict[str, str]
NotifyLineups: TypeAlias = dict[str, bool]
Config: TypeAlias = dict[str, Any]
ScheduleRecord: TypeAlias = ProjectionRecord
ScheduleEnrichableTable: TypeAlias = dict[str, ScheduleRecord]


class LineupChange(TypedDict):
    metric: str
    added: list[LineupEntry]
    removed: list[LineupEntry]
    new_lineup: list[LineupEntry]
    old_lineup: list[LineupEntry]
    same_as_etr: NotRequired[bool]


EtrFetchResult: TypeAlias = tuple[ProjectionTable, ProjectionTable, bool, datetime]
FlabsFetchResult: TypeAlias = tuple[ProjectionTable, datetime | None]
ScheduleResult: TypeAlias = tuple[TeamTipoffs, TeamMatchups]
