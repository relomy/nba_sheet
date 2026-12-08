import logging
from typing import cast

import pulp as pl

from nba_sheet.services.projections.parsing import parse_metric, parse_salary_int_required
from nba_sheet.services.types import LineupResult

# DraftKings Classic salary cap, shared by the optimizer and the browser snapshot builder.
SALARY_CAP = 50000
# DraftKings Classic roster slots, shared by the browser snapshot checks and the optimizer drift test.
CLASSIC_SLOTS = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
# Lineups within this many points of the best score count as tied on score. Keep in sync with
# SCORE_TIE_TOLERANCE in web/src/solver.ts; see "Lineup tie-break" in GLOSSARY.md.
SCORE_TIE_TOLERANCE = 1e-6


def _objective_slot_allowed(dk_position: str, pos: str) -> bool:
    """Whether a player with this DK position may fill slot `pos` in the objective."""
    own = dk_position.split("/")
    return (
        pos in own  # Original position
        or (pos == "G" and any(p in ["PG", "SG"] for p in own))
        or (pos == "F" and any(p in ["SF", "PF"] for p in own))
        or pos == "UTIL"  # Include UTIL as an additional option for any player
    )


def _is_selected(var) -> bool:
    """Whether a binary variable is 1; HiGHS may report 0.9999999999999997 rather than exactly 1."""
    return (var.value() or 0) > 0.5


class Optimizer:
    """Take a dictionary of players and solve for the optimal lineup."""

    def __init__(
        self,
        players_data,
        positions_constraints,
        scoring_metric="DK Points",
        ignored_players=None,
        required_players=None,
        logger=None,
    ):
        self.logger = logger or logging.getLogger(__name__)
        self.scoring_metric = scoring_metric  # Scoring metric for optimization
        self.prob = pl.LpProblem("DraftKings_Lineup_Optimization", pl.LpMaximize)

        # Store player data and positional constraints
        # Filter out ignored players and log each ignored player
        self.players = {}
        for name, data in players_data.items():
            if ignored_players and name in ignored_players:
                self.logger.debug(f"Ignoring player: {name}")
            else:
                self.players[name] = data

        # Validate required players
        self.required_players = []
        for player in required_players or []:
            if player in self.players:
                self.required_players.append(player)
            else:
                self.logger.warning(
                    "Required player '%s' is not in players_data and will be skipped.",
                    player,
                )

        self.positions_constraints = positions_constraints
        self._diversity_rows: list[tuple[frozenset[str], int, str]] = []

    def get_optimal_lineup(self) -> LineupResult | None:
        self._diversity_rows = []
        return self._solve_tie_broken(log_non_optimal=True)

    def get_top_lineups(self, count=5, min_lineup_diff=2) -> list[LineupResult]:
        if count <= 0:
            self.logger.warning("Top-N optimization skipped because count=%s is not positive.", count)
            return []

        self.logger.info(
            "Top-N optimization starting: metric=%s requested=%d min_lineup_diff=%d",
            self.scoring_metric,
            count,
            min_lineup_diff,
        )
        self._diversity_rows = []
        top_lineups = []
        total_key = "Total " + self.scoring_metric

        for lineup_index in range(count):
            lineup = self._solve_tie_broken(log_non_optimal=False)
            if not lineup:
                if lineup_index == 0:
                    self.logger.warning(
                        "Top-N optimization found no feasible lineup: metric=%s requested=%d",
                        self.scoring_metric,
                        count,
                    )
                else:
                    self.logger.info(
                        "Top-N optimization exhausted feasible lineups at rank %d (found=%d requested=%d)",
                        lineup_index + 1,
                        len(top_lineups),
                        count,
                    )
                break

            top_lineups.append(lineup)
            self.logger.debug(
                "Top-N lineup #%d solved: %s=%s salary=%s",
                len(top_lineups),
                total_key,
                lineup.get(total_key, 0.0),
                lineup.get("Total Salary", 0),
            )
            self._add_lineup_diversity_constraint(lineup, min_lineup_diff, lineup_index)

        self.logger.info("Top-N optimization complete: found=%d requested=%d", len(top_lineups), count)
        return top_lineups

    def _build_problem(self, refine=None):
        self.prob = pl.LpProblem("DraftKings_Lineup_Optimization", pl.LpMaximize)
        selected_players = self.create_decision_variables()
        self.define_objective(selected_players)
        self.define_budget_constraint(selected_players)
        self.define_player_count_constraint(selected_players)
        self.define_position_constraints(selected_players)
        self.define_required_players_constraint(selected_players)
        for names, max_overlap, label in self._diversity_rows:
            self.prob += (
                sum(self._player_selected_expression(selected_players, player) for player in names) <= max_overlap,
                label,
            )
        if refine:
            refine(selected_players)
        return selected_players

    def _scored_terms(self, selected_players):
        """(player, variable) pairs the objective counts: salaried players with a positive metric."""
        for player in self.players:
            data = self.players[player]
            if not data["DK Salary"] or parse_metric(data[self.scoring_metric]) <= 0:
                continue
            for pos in data["DK Position"].split("/") + ["UTIL", "G", "F"]:
                if _objective_slot_allowed(data["DK Position"], pos) and (player, pos) in selected_players:
                    yield player, selected_players[(player, pos)]

    def _score_expression(self, selected_players):
        return sum(
            parse_metric(self.players[player][self.scoring_metric]) * var
            for player, var in self._scored_terms(selected_players)
        )

    def _salary_expression(self, selected_players):
        return sum(
            parse_salary_int_required(self.players[player]["DK Salary"]) * var
            for player, var in self._scored_terms(selected_players)
        )

    def _solve_refined(self, refine, *, log_non_optimal=False) -> LineupResult | None:
        selected_players = self._build_problem(refine)
        self.solve_problem()
        return self.extract_optimal_lineup(selected_players, log_non_optimal=log_non_optimal)

    def _solve_tie_broken(self, *, log_non_optimal: bool) -> LineupResult | None:
        """Best score, then highest total salary, then the lineup holding the lowest player IDs.

        Each stage is a separate solve that pins the earlier stages' result, so the score
        objective is never perturbed by the tie-breaks.
        """
        best = self._solve_refined(None, log_non_optimal=log_non_optimal)
        if best is None:
            return None
        score_floor = cast(dict, best)["Total " + self.scoring_metric] - SCORE_TIE_TOLERANCE

        def pin_score(selected_players):
            self.prob += (self._score_expression(selected_players) >= score_floor, "Score tie floor")

        def maximize_salary(selected_players):
            pin_score(selected_players)
            self.prob.setObjective(self._salary_expression(selected_players))

        best = self._solve_refined(maximize_salary) or best
        salary_floor = best["Total Salary"]

        def pin_salary(selected_players):
            pin_score(selected_players)
            self.prob += (self._salary_expression(selected_players) >= salary_floor, "Salary tie floor")

        return self._prefer_lowest_player_ids(best, pin_salary)

    def _prefer_lowest_player_ids(self, best: LineupResult, pin_ties) -> LineupResult:
        """Among lineups tied on score and salary, keep the one holding the lowest player IDs.

        Walks players in ID order, keeping each one that some tied lineup can still include.
        """
        names = {player["Name"] for player in best["Lineup"]}

        def another_lineup(selected_players):
            pin_ties(selected_players)
            self.prob += (
                sum(self._player_selected_expression(selected_players, player) for player in names) <= len(names) - 1,
                "Other tied lineup",
            )

        if self._solve_refined(another_lineup) is None:
            return best

        kept: list[str] = []
        for player in sorted(self.players, key=str):
            if len(kept) == len(names):
                break
            if player in names:
                kept.append(player)
                continue
            data = self.players[player]
            if not data["DK Salary"] or parse_metric(data[self.scoring_metric]) <= 0:
                continue

            def include(selected_players, pinned=(*kept, player)):
                pin_ties(selected_players)
                for pinned_player in pinned:
                    self.prob += (
                        self._player_selected_expression(selected_players, pinned_player) >= 1,
                        f"Keep {pinned_player}",
                    )

            alternative = self._solve_refined(include)
            if alternative is not None:
                best = alternative
                names = {entry["Name"] for entry in best["Lineup"]}
                kept.append(player)
        return best

    # Helper methods
    def create_decision_variables(self):
        selected_players = {}
        for player, player_data in self.players.items():
            # Skip players without a salary
            if not player_data["DK Salary"]:
                continue

            # Create decision variable for each eligible position
            roster_positions = player_data["DK Position"].split("/")
            for pos in roster_positions:
                selected_players[(player, pos)] = self.prob.add_variable(f"{player}_{pos}", 0, 1, pl.LpInteger)

            # Create additional decision variables for G and F if applicable
            if "PG" in roster_positions or "SG" in roster_positions:
                selected_players[(player, "G")] = self.prob.add_variable(f"{player}_G", 0, 1, pl.LpInteger)
            if "SF" in roster_positions or "PF" in roster_positions:
                selected_players[(player, "F")] = self.prob.add_variable(f"{player}_F", 0, 1, pl.LpInteger)

            # Create a decision variable for UTIL position
            selected_players[(player, "UTIL")] = self.prob.add_variable(f"{player}_UTIL", 0, 1, pl.LpInteger)
        return selected_players

    def define_required_players_constraint(self, selected_players):
        """Ensure that required players are included in the lineup."""
        for player in self.required_players:
            self.prob += (
                self._player_selected_expression(selected_players, player) >= 1,
                f"Required player {player} must be in the lineup",
            )

    def _player_selected_expression(self, selected_players, player):
        return sum(
            selected_players[(player, pos)]
            for pos in self.players[player]["DK Position"].split("/") + ["UTIL", "G", "F"]
            if (player, pos) in selected_players
        )

    def _add_lineup_diversity_constraint(self, lineup, min_lineup_diff, lineup_index):
        lineup_player_names = frozenset(player["Name"] for player in lineup["Lineup"])
        max_overlap = len(lineup_player_names) - min_lineup_diff
        self._diversity_rows.append((lineup_player_names, max_overlap, f"Top lineup diversity {lineup_index + 1}"))

    def define_budget_constraint(self, selected_players):
        budget = SALARY_CAP
        total_salary = sum(
            parse_salary_int_required(self.players[player]["DK Salary"]) * selected_players[(player, pos)]
            for player in self.players
            if self.players[player]["DK Salary"]  # Only include players with a salary
            for pos in self.players[player]["DK Position"].split("/") + ["UTIL", "G", "F"]
            if (player, pos) in selected_players  # Only include if decision variable exists
        )
        # Apply the budget constraint
        self.prob += (total_salary <= budget, "Budget Constraint")

    def define_player_count_constraint(self, selected_players):
        for player in self.players:
            if not self.players[player]["DK Salary"]:
                continue  # Skip players without a salary
            # Ensure each player fills only one slot (primary, G, F, or UTIL)
            self.prob += (
                sum(
                    selected_players[(player, pos)]
                    for pos in self.players[player]["DK Position"].split("/") + ["UTIL", "G", "F"]
                    if (player, pos) in selected_players  # Only include if decision variable exists
                )
                <= 1,
                f"Only one position for player {player}",
            )

    def define_objective(self, selected_players):
        # Use the selected scoring metric for optimization, ignoring players with a zero metric
        self.prob += (
            sum(
                parse_metric(self.players[player][self.scoring_metric]) * selected_players[(player, pos)]
                for player in self.players
                if self.players[player]["DK Salary"]  # Only include players with a salary
                and parse_metric(self.players[player][self.scoring_metric]) > 0  # Only include if metric > 0
                for pos in self.players[player]["DK Position"].split("/") + ["UTIL", "G", "F"]
                if _objective_slot_allowed(self.players[player]["DK Position"], pos)
                and (player, pos) in selected_players  # Ensure decision variable exists
            ),
            "Total Points",
        )

    def _eligible_players(self, position_ok):
        """Players with positive scoring metric and salary whose positions satisfy position_ok(dk_positions)."""
        eligible = []
        for player in self.players:
            data = self.players[player]
            dk_positions = data["DK Position"].split("/")
            metric_value = parse_metric(data.get(self.scoring_metric, 0))
            if position_ok(dk_positions) and data["DK Salary"] and metric_value > 0:
                eligible.append((player, metric_value))
        return eligible

    def _log_eligibility(self, print_eligibility, label, eligible):
        if print_eligibility:
            self.logger.debug(f"Eligible {label} players with {self.scoring_metric}: {eligible}")

    def _apply_position_constraint(
        self, selected_players, position, eligible, count, description, *, check_membership=False
    ):
        if check_membership:
            position_constraint = sum(
                selected_players[(player, position)] for player, _ in eligible if (player, position) in selected_players
            )
        else:
            position_constraint = sum(selected_players[(player, position)] for player, _ in eligible)
        self.prob += (position_constraint == count, description)

    def _apply_primary_position_constraints(self, selected_players, print_eligibility):
        for position, count in self.positions_constraints.items():
            if position in ("G", "F", "UTIL"):  # Handled separately
                continue
            eligible_primary = self._eligible_players(lambda positions, position=position: position in positions)
            self._log_eligibility(print_eligibility, position, eligible_primary)
            self._apply_position_constraint(
                selected_players, position, eligible_primary, count, f"{count} players required for {position}"
            )

    def define_position_constraints(self, selected_players, print_eligibility=False):
        self._apply_primary_position_constraints(selected_players, print_eligibility)

        # Define exact constraint for the G position (PG or SG)
        eligible_g = self._eligible_players(lambda positions: "PG" in positions or "SG" in positions)
        self._log_eligibility(print_eligibility, "G", eligible_g)
        self._apply_position_constraint(
            selected_players,
            "G",
            eligible_g,
            self.positions_constraints["G"],
            "G Position Constraint",
            check_membership=True,
        )

        # Define exact constraint for the F position (SF or PF)
        eligible_f = self._eligible_players(lambda positions: "SF" in positions or "PF" in positions)
        self._log_eligibility(print_eligibility, "F", eligible_f)
        self._apply_position_constraint(
            selected_players,
            "F",
            eligible_f,
            self.positions_constraints["F"],
            "F Position Constraint",
            check_membership=True,
        )

        # Define exact constraint for the UTIL position (any player with positive metric)
        eligible_util = self._eligible_players(lambda _positions: True)
        self._log_eligibility(print_eligibility, "UTIL", eligible_util)
        self._apply_position_constraint(
            selected_players,
            "UTIL",
            eligible_util,
            self.positions_constraints["UTIL"],
            "UTIL Position Constraint",
            check_membership=True,
        )

    def solve_problem(self):
        self.solve_stats = self.prob.solve(pl.HiGHS(msg=False))

    def extract_optimal_lineup(self, selected_players, *, log_non_optimal: bool = True) -> LineupResult | None:
        optimal_players = []
        if self.solve_stats.status == pl.LpSolveStatus.Optimal:
            total_points = 0
            total_salary = 0

            for (player, pos), var in selected_players.items():
                if _is_selected(var):
                    player_data = self.players[player]
                    raw_minutes = player_data.get("Minutes", 0.0)
                    try:
                        minutes = float(raw_minutes)
                    except (TypeError, ValueError):
                        minutes = 0.0
                    # Only include player if scoring metric > 0
                    metric_value = parse_metric(player_data.get(self.scoring_metric, 0))
                    if metric_value > 0:
                        optimal_players.append(
                            {
                                "Name": player,
                                "Position": pos,
                                "Team": player_data.get("Team", ""),
                                "Salary": parse_salary_int_required(player_data["DK Salary"]),
                                self.scoring_metric: metric_value,  # Use scoring metric as key
                                "Minutes": minutes,
                            }
                        )
                        total_points += metric_value
                        total_salary += parse_salary_int_required(player_data["DK Salary"])
            # The scoring metric names the keys at runtime, which a TypedDict literal cannot express.
            return cast(
                LineupResult,
                {
                    "Lineup": optimal_players,
                    "Total " + self.scoring_metric: total_points,  # Label reflects the selected scoring metric
                    "Total Salary": total_salary,
                },
            )
        else:
            if log_non_optimal:
                self.logger.error("Optimization did not find an optimal solution.")
            else:
                self.logger.debug("Optimization solve status=%s", self.solve_stats.status.name)
            return None
