"""Pure helpers for NBA sheet value formatting."""

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from nba_sheet.services.metrics import ETR

if TYPE_CHECKING:
    from nba_sheet.services.types import EtrTopNAnalysis, OptimalLineups


def build_player_list_values(players_info: list[str]) -> list[list[Any]]:
    values: list[list[Any]] = [["Name"]]
    for player in players_info:
        values.append([player])
    return values


def _format_player_group(players: list[str]) -> str:
    return ", ".join(players) if players else "None"


def _build_etr_topn_analysis_values(etr_topn_analysis: "EtrTopNAnalysis") -> list[list[Any]]:
    values: list[list[Any]] = [
        [
            "ETR Top-N Analysis",
            f"{etr_topn_analysis['found_count']} of {etr_topn_analysis['requested_count']} lineups found",
        ],
        [
            "Settings",
            (
                f"Min lineup diff: {etr_topn_analysis['min_lineup_diff']} | "
                f"Must-have threshold: {etr_topn_analysis['must_have_min_appearances']}"
            ),
        ],
        ["Core", _format_player_group(etr_topn_analysis["core_locks"])],
        ["Must-Have", _format_player_group(etr_topn_analysis["must_haves"])],
        ["Strong Pool", _format_player_group(etr_topn_analysis["strong_pool"])],
    ]

    warning = etr_topn_analysis.get("warning")
    if warning:
        values.append(["Warning", warning])

    values.append([])
    values.append(["Player", "Team", "Pos", "Appearances", "Exposure %", f"Avg {ETR.key}"])
    for exposure in etr_topn_analysis["exposures"]:
        values.append(
            [
                exposure["name"],
                exposure["team"],
                exposure["position"],
                exposure["appearances"],
                exposure["exposure_pct"],
                exposure["avg_points"],
            ]
        )

    values.append([])
    values.append(["Rank", "Total Points", "Salary"])
    for idx, lineup in enumerate(etr_topn_analysis["ranked_lineups"], start=1):
        values.append([idx, lineup.get(f"Total {ETR.key}", ""), lineup.get("Total Salary", "")])

    return values


def build_lineup_values(
    optimal_lineups: "OptimalLineups",
    etr_topn_analysis: "EtrTopNAnalysis | None" = None,
) -> list[list[Any]]:
    values: list[list[Any]] = []

    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]

    for scoring_metric, optimal_lineup in optimal_lineups.items():
        headers = [
            "Name",
            "Position",
            "Team",
            "Salary",
            scoring_metric,
            "Game",
            "Tipoff (ET)",
        ]
        values.append(headers)

        sorted_lineup = sorted(
            optimal_lineup["Lineup"],
            key=lambda x: position_order.index(x["Position"]),
        )

        for player in sorted_lineup:
            player_row = [
                player["Name"],
                player["Position"],
                player["Team"],
                player["Salary"],
                player.get(scoring_metric, ""),
                player.get("Game", ""),
                player.get("Tipoff (ET)", ""),
            ]
            values.append(player_row)

        lineup_fields: Mapping[str, object] = dict(optimal_lineup)  # the total key is named by the metric
        values.append(
            [
                "Total",
                "",
                "",
                optimal_lineup["Total Salary"],
                lineup_fields["Total " + scoring_metric],
                "",
                "",
            ]
        )

        values.append([])

    if etr_topn_analysis is not None:
        values.extend(_build_etr_topn_analysis_values(etr_topn_analysis))

    return values
