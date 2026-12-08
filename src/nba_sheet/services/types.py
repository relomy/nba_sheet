from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal, NotRequired, TypeAlias, TypedDict

if TYPE_CHECKING:
    from nba_sheet.services.opto_comparison import OptoComparison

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
        "DK Salary": str | None,
        "Salary": int,
        "Minutes": ProjectionMetricValue,
        "DK Points": ProjectionMetricValue,
        "Avg DK Points": ProjectionMetricValue,
        "ETR DK Points": ProjectionMetricValue,
        "FL DK Points": ProjectionMetricValue,
        "DK Ceiling": ProjectionMetricValue | None,
        "DK Own": ProjectionMetricValue | None,
        "PTS/$1k": ProjectionMetricValue,
        "Game": str,
        "Tipoff (ET)": str | None,
        "TipoffUtc": str,
        "TipoffSortKey": str,
        "site": str,
        "slateId": str,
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


class TopNStructureSnapshot(TypedDict):
    requested_count: int
    found_count: int
    min_lineup_diff: int
    must_have_min_appearances: int
    core_locks: list[str]
    must_haves: list[str]
    strong_pool: list[str]
    exposures: list[EtrExposureRow]


class TopNStabilizationState(TypedDict):
    snapshot: TopNStructureSnapshot | None
    started_at: datetime | None
    fingerprint: str | None
    run_count: int


class TopNCooldownState(TypedDict):
    snapshot: TopNStructureSnapshot | None
    until: datetime | None


class TopNStructureNotificationState(TypedDict):
    last_sent_topn_snapshot: TopNStructureSnapshot
    last_topn_alert_sent_at: datetime | None
    pending_stabilization: TopNStabilizationState
    deferred_cooldown: TopNCooldownState


class TopNExposureMove(TypedDict):
    name: str
    baseline_exposure_pct: float
    current_exposure_pct: float
    delta_pp: float


class TopNStructureDiff(TypedDict):
    core_added: list[str]
    core_removed: list[str]
    must_have_added: list[str]
    must_have_removed: list[str]
    strong_pool_added: list[str]
    strong_pool_removed: list[str]
    feasibility_toggled: bool
    feasibility_from: bool
    feasibility_to: bool
    exposure_movers: list[TopNExposureMove]


TopNStructureNotificationAction: TypeAlias = Literal["send", "defer", "suppress"]


class TopNStructureNotificationDecision(TypedDict):
    action: TopNStructureNotificationAction
    reasons: list[str]
    message: str | None
    container: dict | None
    next_state: TopNStructureNotificationState
    snapshot: TopNStructureSnapshot
    diff: TopNStructureDiff


OptimalLineups: TypeAlias = dict[str, LineupResult]
StoredLineups: TypeAlias = dict[str, LineupResult]


class PlayerProjection(TypedDict):
    points: float
    minutes: float


# Player name -> projected points (the Metric's Projection field) and minutes.
ProjectionSnapshot: TypeAlias = dict[str, PlayerProjection]


@dataclass(frozen=True)
class PlayerDeltas:
    """A player's change in projected points and minutes; ``None`` where there is none to show."""

    points: float | None = None
    minutes: float | None = None
    # The projected minutes at the baseline and now; ``None`` with no baseline entry.
    minutes_before: float | None = None
    minutes_now: float | None = None


class MetricNotificationState(TypedDict):
    current_lineup: LineupResult
    last_notified_lineup: LineupResult | None
    # Player delta baseline: the Metric's full projection table when last_notified_lineup was sent.
    last_notified_projections: ProjectionSnapshot | None
    pending_bootstrap_notification: bool
    # Set when this Metric's last notification failed to send; the next run re-sends it.
    undelivered: bool
    # The DEBUG note of that undelivered notification, so its re-send is a DEBUG send too; else None.
    undelivered_debug_note: str | None


NotificationStateByMetric: TypeAlias = dict[str, MetricNotificationState]
TeamTipoffs: TypeAlias = dict[str, datetime]
TeamMatchups: TypeAlias = dict[str, str]
NotifyLineups: TypeAlias = dict[str, bool]
Config: TypeAlias = dict[str, Any]
ScheduleRecord: TypeAlias = ProjectionRecord
ScheduleEnrichableTable: TypeAlias = dict[str, ScheduleRecord]


class LineupChange(TypedDict):
    metric: str
    # The new Opto against the rendered baseline Opto (``notification_delivery.rendered_baseline_lineup``).
    comparison: OptoComparison
    # Set by the notifications pipeline, the one place that decides whether an Averaged Opto matches ETR.
    same_as_etr: NotRequired[bool]
    player_deltas: NotRequired[dict[str, PlayerDeltas]]
    # Set with ``player_deltas`` when the Metric has no Player delta baseline, so no Why can be given.
    no_baseline: NotRequired[bool]


EtrFetchResult: TypeAlias = tuple[ProjectionTable, ProjectionTable, bool, datetime]
FlabsFetchResult: TypeAlias = tuple[ProjectionTable, datetime | None]
ScheduleResult: TypeAlias = tuple[TeamTipoffs, TeamMatchups]
