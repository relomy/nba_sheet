from __future__ import annotations

from datetime import datetime
from typing import Any, NotRequired, TypeAlias, TypedDict

from dfs_common.discord import WebhookSender

from services.dfs_sheet_service import DfsSheetService
from services.implementations.etr.schema import DictTable
from services.implementations.etr_service import EtrService
from services.implementations.flabs_service import FlabsService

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
OptimalLineups: TypeAlias = dict[str, LineupResult]
StoredLineups: TypeAlias = dict[str, LineupResult]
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


class SetupData(TypedDict):
    config: Config
    sheet: DfsSheetService
    bot: WebhookSender
    send_notifications: bool
    notify_lineups: NotifyLineups
    last_updated_etr: datetime | None
    last_updated_flabs: datetime | None
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    required_players_signature: str
    ignored_players_signature: str
    constraints_changed: bool
    flabs_service: FlabsService | None
    etr_service: EtrService
    force_update: bool
    flabs_created_dt: NotRequired[datetime]
    flabs_changed: NotRequired[bool]
    last_updated_on_etr: NotRequired[datetime]
    etr_changed: NotRequired[bool]
    etr_response: NotRequired[Any]
    metadata: NotRequired[dict[str, Any]]


class ConstraintState(TypedDict):
    required_players: list[str]
    ignored_players: list[str]
    constraint_conflicts: list[str]
    required_players_signature: str
    ignored_players_signature: str
    constraints_changed: bool


EtrFetchResult: TypeAlias = tuple[DictTable, DictTable, bool, datetime]
FlabsFetchResult: TypeAlias = tuple[ProjectionTable, datetime]
ScheduleResult: TypeAlias = tuple[TeamTipoffs, TeamMatchups]
