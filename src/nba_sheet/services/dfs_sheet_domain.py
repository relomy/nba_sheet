"""Pure helpers for NBA sheet value formatting."""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from nba_sheet.services.types import OptimalLineups


def build_player_list_values(players_info: list[str]) -> list[list[Any]]:
    values: list[list[Any]] = [["Name"]]
    for player in players_info:
        values.append([player])
    return values


def build_lineup_values(optimal_lineups: "OptimalLineups") -> list[list[Any]]:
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

        values.append(
            [
                "Total",
                "",
                "",
                optimal_lineup["Total Salary"],
                optimal_lineup["Total " + scoring_metric],
                "",
                "",
            ]
        )

        values.append([])

    return values
