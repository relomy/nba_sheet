from __future__ import annotations

import logging
from copy import deepcopy
from typing import Any, TypedDict, cast
from zoneinfo import ZoneInfo

from nba_sheet.services.implementations.optimizer import Optimizer
from nba_sheet.services.late_swap import LateSwapLogMode, rebalance_for_late_swap
from nba_sheet.services.metrics import AVERAGED, ETR, FL
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.types import (
    EtrExposureRow,
    EtrTopNAnalysis,
    LineupEntry,
    LineupResult,
    OptimalLineups,
    ProjectionTable,
    TeamMatchups,
    TeamTipoffs,
)


class _EtrTopNExposureStats(TypedDict):
    appearances: int
    total_points: float
    team: str
    position: str


def _annotate_lineup_player(
    player: LineupEntry,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
    player_source: ProjectionTable,
    eligibility_fallback: ProjectionTable | None,
) -> None:
    eastern = ZoneInfo("America/New_York")
    tm = (player.get("Team") or "").upper()
    tip = team_tipoffs.get(tm)
    player["Game"] = team_matchups.get(tm, "")
    player["Tipoff (ET)"] = tip.astimezone(eastern).strftime("%Y-%m-%d %H:%M") if tip else ""
    player["TipoffUtc"] = tip.isoformat().replace("+00:00", "Z") if tip else ""
    player["TipoffSortKey"] = str(int(tip.timestamp())) if tip else ""

    player_name = str(player.get("Name", ""))
    base = player_source.get(player_name, {})
    if eligibility_fallback:
        base = eligibility_fallback.get(player_name, base)
    player["Eligible"] = base.get("YPosition") or base.get("DK Position") or player.get("Position") or ""


def _finalize_lineup_for_output(
    metric_key: str,
    lineup_result: LineupResult | None,
    delta_metric: str,
    player_source: ProjectionTable,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
    logger: logging.Logger,
    eligibility_fallback: ProjectionTable | None = None,
    *,
    late_swap_log_mode: LateSwapLogMode = LateSwapLogMode.DEFAULT,
) -> LineupResult | None:
    if not lineup_result or "Lineup" not in lineup_result:
        return None
    finalized_lineup_result = deepcopy(lineup_result)
    raw_lineup = finalized_lineup_result.get("Lineup")
    if not isinstance(raw_lineup, list) or not raw_lineup:
        return None
    lineup_entries = cast(list[LineupEntry], raw_lineup)

    for player in lineup_entries:
        _annotate_lineup_player(player, team_tipoffs, team_matchups, player_source, eligibility_fallback)

    # The metric keys are dynamic, which a TypedDict cannot express; these are plain dicts at runtime.
    for player in cast(list[dict[str, Any]], lineup_entries):
        if delta_metric in player:
            player[metric_key] = player.pop(delta_metric)

    total_key = "Total " + delta_metric
    if total_key in finalized_lineup_result:
        totals = cast(dict[str, Any], finalized_lineup_result)
        totals["Total " + metric_key] = totals.pop(total_key)

    finalized_lineup_result["Lineup"] = rebalance_for_late_swap(
        lineup_entries,
        team_tipoffs,
        logger=logger,
        log_mode=late_swap_log_mode,
    )
    return finalized_lineup_result


def _compute_exposure_stats(ranked_lineups: list[LineupResult]) -> dict[str, _EtrTopNExposureStats]:
    exposure_stats: dict[str, _EtrTopNExposureStats] = {}

    for lineup in ranked_lineups:
        raw_lineup = lineup.get("Lineup")
        if not isinstance(raw_lineup, list):
            continue
        for player in raw_lineup:
            name = str(player.get("Name", ""))
            if not name:
                continue
            points = float(player.get(ETR.key, 0.0) or 0.0)
            stats = exposure_stats.setdefault(
                name,
                {
                    "appearances": 0,
                    "total_points": 0.0,
                    "team": "",
                    "position": "",
                },
            )
            stats["appearances"] += 1
            stats["total_points"] += points
            if not stats["team"]:
                stats["team"] = str(player.get("Team", ""))
            if not stats["position"]:
                # Display-only exposure position: capture the first observed eligibility text.
                stats["position"] = str(player.get("Eligible") or player.get("Position") or "")

    return exposure_stats


def _build_exposure_rows(exposure_stats: dict[str, _EtrTopNExposureStats], found_count: int) -> list[EtrExposureRow]:
    exposures: list[EtrExposureRow] = []
    for name, stats in exposure_stats.items():
        appearances = stats["appearances"]
        exposure_pct = (appearances / found_count * 100.0) if found_count else 0.0
        avg_points = (stats["total_points"] / appearances) if appearances else 0.0
        exposures.append(
            {
                "name": name,
                "team": stats["team"],
                "position": stats["position"],
                "appearances": appearances,
                "exposure_pct": round(exposure_pct, 1),
                "avg_points": round(avg_points, 2),
            }
        )
    exposures.sort(key=lambda row: (-row["appearances"], -row["avg_points"], row["name"]))
    return exposures


def _compute_core_locks(exposures: list[EtrExposureRow], found_count: int) -> list[str]:
    return [row["name"] for row in exposures if found_count and row["appearances"] == found_count]


def _compute_must_haves(
    exposures: list[EtrExposureRow], core_set: set[str], must_have_min_appearances: int
) -> list[str]:
    return [
        row["name"]
        for row in exposures
        if row["name"] not in core_set and row["appearances"] >= must_have_min_appearances
    ]


def _compute_strong_pool(exposures: list[EtrExposureRow], core_set: set[str], must_have_set: set[str]) -> list[str]:
    return [
        row["name"]
        for row in exposures
        if row["name"] not in core_set and row["name"] not in must_have_set and row["appearances"] > 1
    ]


def _classify_exposure_tiers(
    exposures: list[EtrExposureRow], found_count: int, must_have_min_appearances: int
) -> tuple[list[str], list[str], list[str]]:
    core_locks = _compute_core_locks(exposures, found_count)
    core_set = set(core_locks)
    must_haves = _compute_must_haves(exposures, core_set, must_have_min_appearances)
    must_have_set = set(must_haves)
    strong_pool = _compute_strong_pool(exposures, core_set, must_have_set)
    return core_locks, must_haves, strong_pool


def _build_etr_topn_analysis(
    ranked_lineups: list[LineupResult],
    requested_count: int,
    min_lineup_diff: int,
    must_have_min_appearances: int,
) -> EtrTopNAnalysis:
    found_count = len(ranked_lineups)
    exposure_stats = _compute_exposure_stats(ranked_lineups)
    exposures = _build_exposure_rows(exposure_stats, found_count)
    core_locks, must_haves, strong_pool = _classify_exposure_tiers(exposures, found_count, must_have_min_appearances)

    warning = None
    if found_count < requested_count:
        warning = f"Requested {requested_count} ETR Top-N lineups but found {found_count}."

    return {
        "requested_count": requested_count,
        "found_count": found_count,
        "min_lineup_diff": min_lineup_diff,
        "must_have_min_appearances": must_have_min_appearances,
        "core_locks": core_locks,
        "must_haves": must_haves,
        "strong_pool": strong_pool,
        "exposures": exposures,
        "ranked_lineups": ranked_lineups,
        "warning": warning,
    }


def _optimize_etr_top_n_lineups(
    data_dict: ProjectionTable,
    constraints: dict[str, int],
    ignored_players: list[str],
    required_players: list[str],
    setup_data: SetupData,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
    logger: logging.Logger,
) -> tuple[LineupResult | None, EtrTopNAnalysis | None]:
    requested_count = int(setup_data.get("top_lineups_count", 5))
    min_lineup_diff = int(setup_data.get("min_lineup_diff", 2))
    must_have_min_appearances = int(setup_data.get("must_have_min_appearances", 4))
    logger.info(
        "ETR Top-N optimization starting: requested=%d min_lineup_diff=%d must_have_min_appearances=%d",
        requested_count,
        min_lineup_diff,
        must_have_min_appearances,
    )
    etr_optimizer = Optimizer(
        data_dict,
        constraints,
        scoring_metric=ETR.projection_field,
        ignored_players=ignored_players,
        required_players=required_players,
    )
    top_lineups = etr_optimizer.get_top_lineups(count=requested_count, min_lineup_diff=min_lineup_diff)
    ranked_lineups: list[LineupResult] = []
    for lineup in top_lineups:
        finalized = _finalize_lineup_for_output(
            ETR.key,
            lineup,
            ETR.projection_field,
            data_dict,
            team_tipoffs=team_tipoffs,
            team_matchups=team_matchups,
            logger=logger,
            late_swap_log_mode=LateSwapLogMode.QUIET,
        )
        if finalized:
            ranked_lineups.append(finalized)

    etr_topn_analysis = _build_etr_topn_analysis(
        ranked_lineups,
        requested_count=requested_count,
        min_lineup_diff=min_lineup_diff,
        must_have_min_appearances=must_have_min_appearances,
    )
    logger.info(
        "ETR Top-N optimization completed: found=%d requested=%d",
        etr_topn_analysis["found_count"],
        etr_topn_analysis["requested_count"],
    )
    if etr_topn_analysis.get("warning"):
        logger.warning("%s", etr_topn_analysis["warning"])

    optimal_lineup = deepcopy(ranked_lineups[0]) if ranked_lineups else None
    if optimal_lineup:
        logger.info(
            "Canonical ETR lineup set from Top-N rank #1: total_points=%.2f salary=%s",
            float(ranked_lineups[0].get(f"Total {ETR.key}", 0.0)),
            ranked_lineups[0].get("Total Salary", 0),
        )
    return optimal_lineup, etr_topn_analysis


def _optimize_averaged_lineup(
    data_dict: ProjectionTable,
    combined_dict: ProjectionTable,
    constraints: dict[str, int],
    ignored_players: list[str],
    required_players: list[str],
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
    logger: logging.Logger,
) -> LineupResult | None:
    optimizer = Optimizer(
        combined_dict,
        constraints,
        scoring_metric=AVERAGED.projection_field,
        ignored_players=ignored_players,
        required_players=required_players,
    )
    lineup = optimizer.get_optimal_lineup()
    logger.debug("Rebalancing Averaged lineup for late-swap flexibility...")
    return _finalize_lineup_for_output(
        AVERAGED.key,
        lineup,
        AVERAGED.projection_field,
        combined_dict,
        team_tipoffs=team_tipoffs,
        team_matchups=team_matchups,
        logger=logger,
        eligibility_fallback=data_dict,
        late_swap_log_mode=LateSwapLogMode.DEFAULT,
    )


def _optimize_flabs_lineup(
    flabs_dict: ProjectionTable,
    data_dict: ProjectionTable,
    constraints: dict[str, int],
    ignored_players: list[str],
    required_players: list[str],
    etr_data_available: bool,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
    logger: logging.Logger,
) -> LineupResult | None:
    optimizer = Optimizer(
        flabs_dict,
        constraints,
        scoring_metric=FL.projection_field,
        ignored_players=ignored_players,
        required_players=required_players,
    )
    flabs_lineup = optimizer.get_optimal_lineup()
    logger.debug("Rebalancing FLABS lineup for late-swap flexibility...")
    return _finalize_lineup_for_output(
        FL.key,
        flabs_lineup,
        FL.projection_field,
        flabs_dict,
        team_tipoffs=team_tipoffs,
        team_matchups=team_matchups,
        logger=logger,
        eligibility_fallback=data_dict if etr_data_available else None,
        late_swap_log_mode=LateSwapLogMode.DEFAULT,
    )


def optimize_lineups(
    data_dict: ProjectionTable,
    combined_dict: ProjectionTable,
    flabs_dict: ProjectionTable,
    etr_data_available: bool,
    setup_data: SetupData,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
) -> tuple[OptimalLineups, EtrTopNAnalysis | None]:
    """Run lineup optimizations."""
    logger = logging.getLogger(__name__)
    constraints = {
        "PG": 1,
        "SG": 1,
        "SF": 1,
        "PF": 1,
        "C": 1,
        "G": 1,
        "F": 1,
        "UTIL": 1,
    }
    ignored_players = setup_data["ignored_players"]
    required_players = setup_data["required_players"]

    optimal_lineups: OptimalLineups = {}
    etr_topn_analysis: EtrTopNAnalysis | None = None
    if etr_data_available:
        canonical_lineup, etr_topn_analysis = _optimize_etr_top_n_lineups(
            data_dict,
            constraints,
            ignored_players,
            required_players,
            setup_data,
            team_tipoffs,
            team_matchups,
            logger,
        )
        if canonical_lineup:
            optimal_lineups[ETR.key] = canonical_lineup

    if combined_dict:
        averaged_lineup = _optimize_averaged_lineup(
            data_dict,
            combined_dict,
            constraints,
            ignored_players,
            required_players,
            team_tipoffs,
            team_matchups,
            logger,
        )
        if averaged_lineup:
            optimal_lineups[AVERAGED.key] = averaged_lineup

    if flabs_dict:
        finalized_flabs = _optimize_flabs_lineup(
            flabs_dict,
            data_dict,
            constraints,
            ignored_players,
            required_players,
            etr_data_available,
            team_tipoffs,
            team_matchups,
            logger,
        )
        if finalized_flabs:
            optimal_lineups[FL.key] = finalized_flabs

    return optimal_lineups, etr_topn_analysis
