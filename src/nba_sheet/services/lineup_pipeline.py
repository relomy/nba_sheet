from __future__ import annotations

import logging
from typing import cast
from zoneinfo import ZoneInfo

from nba_sheet.services.implementations.optimizer import Optimizer
from nba_sheet.services.late_swap import rebalance_for_late_swap
from nba_sheet.services.pipeline_types import SetupData
from nba_sheet.services.types import (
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

    lineup_result["Lineup"] = rebalance_for_late_swap(lineup_entries, team_tipoffs, logger=logger)
    return lineup_result


def optimize_lineups(
    data_dict: ProjectionTable,
    combined_dict: ProjectionTable,
    flabs_dict: ProjectionTable,
    etr_data_available: bool,
    setup_data: SetupData,
    team_tipoffs: TeamTipoffs,
    team_matchups: TeamMatchups,
) -> OptimalLineups:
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
    if etr_data_available:
        scoring_metrics.append("DK Points")
    if combined_dict:
        scoring_metrics.append("Avg DK Points")

    ignored_players = setup_data["ignored_players"]
    required_players = setup_data["required_players"]

    optimal_lineups: OptimalLineups = {}
    metric_labels = {
        "DK Points": "ETR DK Points",
        "Avg DK Points": "Averaged DK Points",
    }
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
        logger.debug(f"Rebalancing {metric} lineup for late-swap flexibility...")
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

    return optimal_lineups
