from __future__ import annotations

import logging
from typing import cast
from zoneinfo import ZoneInfo

from nba_sheet.services.implementations.optimizer import Optimizer
from nba_sheet.services.late_swap import rebalance_for_late_swap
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
    late_swap_debug_details: bool = True,
    late_swap_log_position_changes: bool = True,
) -> LineupResult | None:
    if not lineup_result or "Lineup" not in lineup_result:
        return None
    raw_lineup = lineup_result.get("Lineup")
    if not isinstance(raw_lineup, list) or not raw_lineup:
        return None
    lineup_entries = cast(list[LineupEntry], raw_lineup)

    eastern = ZoneInfo("America/New_York")
    for player in lineup_entries:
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

    for player in lineup_entries:
        if delta_metric in player:
            player[metric_key] = player.pop(delta_metric)

    total_key = "Total " + delta_metric
    if total_key in lineup_result:
        lineup_result["Total " + metric_key] = lineup_result.pop(total_key)

    lineup_result["Lineup"] = rebalance_for_late_swap(
        lineup_entries,
        team_tipoffs,
        logger=logger,
        debug_details=late_swap_debug_details,
        log_position_changes=late_swap_log_position_changes,
    )
    return lineup_result


def _build_etr_topn_analysis(
    ranked_lineups: list[LineupResult],
    requested_count: int,
    min_lineup_diff: int,
    must_have_min_appearances: int,
) -> EtrTopNAnalysis:
    found_count = len(ranked_lineups)
    exposure_totals: dict[str, dict[str, float]] = {}
    player_team: dict[str, str] = {}
    player_position: dict[str, str] = {}

    for lineup in ranked_lineups:
        raw_lineup = lineup.get("Lineup")
        if not isinstance(raw_lineup, list):
            continue
        lineup_entries = cast(list[LineupEntry], raw_lineup)
        for player in lineup_entries:
            name = str(player.get("Name", ""))
            if not name:
                continue
            if name not in player_team:
                player_team[name] = str(player.get("Team", ""))
            if name not in player_position:
                player_position[name] = str(player.get("Eligible") or player.get("Position") or "")
            points = float(player.get("ETR DK Points", 0.0) or 0.0)
            stats = exposure_totals.setdefault(name, {"appearances": 0.0, "total_points": 0.0})
            stats["appearances"] += 1
            stats["total_points"] += points

    exposures: list[EtrExposureRow] = []
    for name, stats in exposure_totals.items():
        appearances = int(stats["appearances"])
        exposure_pct = (appearances / found_count * 100.0) if found_count else 0.0
        avg_points = (stats["total_points"] / appearances) if appearances else 0.0
        exposures.append(
            {
                "name": name,
                "team": player_team.get(name, ""),
                "position": player_position.get(name, ""),
                "appearances": appearances,
                "exposure_pct": round(exposure_pct, 1),
                "avg_points": round(avg_points, 2),
            }
        )

    exposures.sort(key=lambda row: (-row["appearances"], -row["avg_points"], row["name"]))
    core_locks = [row["name"] for row in exposures if found_count and row["appearances"] == found_count]
    core_set = set(core_locks)
    must_haves = [
        row["name"]
        for row in exposures
        if row["name"] not in core_set and row["appearances"] >= must_have_min_appearances
    ]
    must_have_set = set(must_haves)
    strong_pool = [
        row["name"]
        for row in exposures
        if row["name"] not in core_set and row["name"] not in must_have_set and row["appearances"] > 1
    ]
    warning = None
    if found_count != requested_count:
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
    scoring_metrics = []
    if combined_dict:
        scoring_metrics.append("Avg DK Points")

    ignored_players = setup_data["ignored_players"]
    required_players = setup_data["required_players"]

    optimal_lineups: OptimalLineups = {}
    etr_topn_analysis: EtrTopNAnalysis | None = None
    metric_labels = {
        "Avg DK Points": "Averaged DK Points",
    }
    if etr_data_available:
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
            scoring_metric="DK Points",
            ignored_players=ignored_players,
            required_players=required_players,
        )
        top_lineups = etr_optimizer.get_top_lineups(count=requested_count, min_lineup_diff=min_lineup_diff)
        ranked_lineups: list[LineupResult] = []
        for lineup in top_lineups:
            finalized = _finalize_lineup_for_output(
                "ETR DK Points",
                lineup,
                "DK Points",
                data_dict,
                team_tipoffs=team_tipoffs,
                team_matchups=team_matchups,
                logger=logger,
                late_swap_debug_details=False,
                late_swap_log_position_changes=False,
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
        if ranked_lineups:
            optimal_lineups["ETR DK Points"] = ranked_lineups[0]
            logger.info(
                "Canonical ETR lineup set from Top-N rank #1: total_points=%.2f salary=%s",
                float(ranked_lineups[0].get("Total ETR DK Points", 0.0)),
                ranked_lineups[0].get("Total Salary", 0),
            )

    for metric in scoring_metrics:
        data = data_dict if metric == "DK Points" else combined_dict
        optimizer = Optimizer(
            data,
            constraints,
            scoring_metric=metric,
            ignored_players=ignored_players,
            required_players=required_players,
        )
        lineup = optimizer.get_optimal_lineup()
        logger.debug("Rebalancing %s lineup for late-swap flexibility...", metric)
        finalized = _finalize_lineup_for_output(
            metric_labels[metric],
            lineup,
            metric,
            data,
            team_tipoffs=team_tipoffs,
            team_matchups=team_matchups,
            logger=logger,
            eligibility_fallback=data_dict if metric == "Avg DK Points" else None,
        )
        if finalized:
            optimal_lineups[metric_labels[metric]] = finalized

    if flabs_dict:
        flabs_optimizer = Optimizer(
            flabs_dict,
            constraints,
            scoring_metric="DK Points",
            ignored_players=ignored_players,
            required_players=required_players,
        )
        flabs_lineup = flabs_optimizer.get_optimal_lineup()
        logger.debug("Rebalancing FLABS lineup for late-swap flexibility...")
        finalized_flabs = _finalize_lineup_for_output(
            "FL DK Points",
            flabs_lineup,
            "DK Points",
            flabs_dict,
            team_tipoffs=team_tipoffs,
            team_matchups=team_matchups,
            logger=logger,
            eligibility_fallback=data_dict if etr_data_available else None,
        )
        if finalized_flabs:
            optimal_lineups["FL DK Points"] = finalized_flabs

    return optimal_lineups, etr_topn_analysis
