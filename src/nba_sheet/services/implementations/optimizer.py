import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import cast

import pulp as pl

from nba_sheet.services.implementations.optimizer_positions import assign_slots, eligible_slots, slot_limits
from nba_sheet.services.projections.parsing import parse_metric, parse_salary_int_required
from nba_sheet.services.types import LineupResult

# DraftKings Classic salary cap, shared by the optimizer and the browser snapshot builder.
SALARY_CAP = 50000
# DraftKings Classic roster slots, shared by the browser snapshot checks and the optimizer drift test.
CLASSIC_SLOTS = ("PG", "SG", "SF", "PF", "C", "G", "F", "UTIL")
# Lineups within this many points of the best score count as tied on score. Keep in sync with
# SCORE_TIE_TOLERANCE in web/src/solver.ts; see "Lineup tie-break" in GLOSSARY.md.
# Why 1e-6: projections are quoted to a couple of decimals, so lineup totals that genuinely differ
# differ by about 0.01 or more, thousands of times the tolerance. A slate total is a few hundred
# points, where double-precision summation noise is around 1e-13 and HiGHS's feasibility tolerance
# is 1e-7, so solver noise stays below the tolerance and a real score gap stays above it.
SCORE_TIE_TOLERANCE = 1e-6
# Tied lineups are found one solve each. Past this many, the lowest-ID rule walks the players
# instead, which costs at most one solve per player however many lineups tie.
MAX_ENUMERATED_TIES = 20


@dataclass(frozen=True)
class DiversityRow:
    """Top-N diversity limit: a later lineup may share at most `max_overlap` players with `names`."""

    names: frozenset[str]
    max_overlap: int
    label: str


# Adds the extra constraints or objective of one tie-break solve, given the problem's variables.
Refinement = Callable[[dict], None]


def _is_selected(var: pl.LpVariable) -> bool:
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

    def get_optimal_lineup(self) -> LineupResult | None:
        return self._solve_tie_broken([], log_non_optimal=True)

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
        diversity_rows: list[DiversityRow] = []
        top_lineups = []
        total_key = "Total " + self.scoring_metric

        for lineup_index in range(count):
            lineup = self._solve_tie_broken(diversity_rows, log_non_optimal=False)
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
            diversity_rows.append(self._diversity_row(lineup, min_lineup_diff, lineup_index))

        self.logger.info("Top-N optimization complete: found=%d requested=%d", len(top_lineups), count)
        return top_lineups

    def _build_problem(self, diversity_rows: list[DiversityRow], refinement: Refinement | None = None):
        self.prob = pl.LpProblem("DraftKings_Lineup_Optimization", pl.LpMaximize)
        selected_players = self.create_decision_variables()
        self.define_objective(selected_players)
        self.define_budget_constraint(selected_players)
        self.define_slot_constraints(selected_players)
        self.define_required_players_constraint(selected_players)
        for row in diversity_rows:
            self.prob += (
                self._selected_count(selected_players, row.names) <= row.max_overlap,
                row.label,
            )
        if refinement:
            refinement(selected_players)
        return selected_players

    def _is_candidate(self, player: str) -> bool:
        """Whether a player can appear in a lineup: salaried with a positive scoring metric.

        The browser solver's `buildLp` applies the same rule (its salary is always present, and
        excluded players are dropped here by `ignored_players`).
        """
        data = self.players[player]
        return bool(data["DK Salary"]) and parse_metric(data.get(self.scoring_metric, 0)) > 0

    def _metric(self, player: str) -> float:
        return parse_metric(self.players[player][self.scoring_metric])

    def _salary(self, player: str) -> int:
        return parse_salary_int_required(self.players[player]["DK Salary"])

    def _score_expression(self, selected_players):
        return pl.lpSum(self._metric(p) * var for p, var in selected_players.items() if self._is_candidate(p))

    def _salary_expression(self, selected_players):
        return pl.lpSum(self._salary(p) * var for p, var in selected_players.items() if self._is_candidate(p))

    def _selected_count(self, selected_players, players):
        return pl.lpSum(selected_players[player] for player in players if player in selected_players)

    def _solve_with(
        self,
        diversity_rows: list[DiversityRow],
        refinement: Refinement | None = None,
        *,
        log_non_optimal=False,
        feasible_by_construction=False,
    ) -> LineupResult | None:
        """Build and solve the problem with one refinement; None when no lineup came back.

        A tie-break solve pins an earlier result, so it is infeasible only when no further tied
        lineup exists. Any other failure, or any failure when `feasible_by_construction`, is
        logged as a warning.
        """
        expect_infeasible = refinement is not None and not feasible_by_construction
        selected_players = self._build_problem(diversity_rows, refinement)
        self.solve_problem()
        lineup = self.extract_optimal_lineup(
            selected_players,
            log_non_optimal=log_non_optimal,
            expect_infeasible=expect_infeasible,
        )
        if lineup is None and refinement is not None:
            self._warn_unexpected_tie_break(feasible_by_construction)
        return lineup

    def _warn_unexpected_tie_break(self, feasible_by_construction: bool) -> None:
        status = self.solve_stats.status
        if feasible_by_construction or status != pl.LpSolveStatus.Infeasible:
            self.logger.warning("Lineup tie-break solve returned no lineup (status=%s).", status.name)

    def _solve_tie_broken(self, diversity_rows: list[DiversityRow], *, log_non_optimal: bool) -> LineupResult | None:
        """Best score, then highest total salary, then the lineup holding the lowest player IDs.

        Each stage is a separate solve that pins the earlier stages' result, so the score
        objective is never perturbed by the tie-breaks. A stage that fails keeps the lineup
        from the stage before it.
        """
        best = self._solve_with(diversity_rows, log_non_optimal=log_non_optimal)
        if best is None:
            return None
        score_floor = self._lineup_score(best) - SCORE_TIE_TOLERANCE

        def pin_score(selected_players):
            self.prob += (self._score_expression(selected_players) >= score_floor, "Score tie floor")

        def maximize_salary(selected_players):
            pin_score(selected_players)
            self.prob.setObjective(self._salary_expression(selected_players))

        # The best-score lineup satisfies the pinned score, so this stage is feasible.
        best = self._solve_with(diversity_rows, maximize_salary, feasible_by_construction=True) or best
        return self._prefer_lowest_player_ids(best, diversity_rows, pin_score, score_floor)

    def _prefer_lowest_player_ids(
        self, best: LineupResult, diversity_rows: list[DiversityRow], pin_score: Refinement, score_floor: float
    ) -> LineupResult:
        """Among lineups tied on score and salary, keep the one holding the lowest player IDs.

        Asks for the next best lineup at `best`'s salary until the score drops below the floor,
        and falls back to walking the players when too many tie to list.
        """
        salary_floor = best["Total Salary"]

        def floor_salary(selected_players):
            self.prob += (self._salary_expression(selected_players) >= salary_floor, "Salary tie floor")

        tied = [best]
        while len(tied) <= MAX_ENUMERATED_TIES:
            other = self._next_best(tied, diversity_rows, floor_salary)
            if other is None or self._lineup_score(other) < score_floor:
                return min(tied, key=self._player_ids)
            tied.append(other)

        def pin_ties(selected_players):
            pin_score(selected_players)
            floor_salary(selected_players)

        return self._walk_player_ids(min(tied, key=self._player_ids), diversity_rows, pin_ties)

    def _lineup_score(self, lineup: LineupResult) -> float:
        return sum(self._metric(entry["Name"]) for entry in lineup["Lineup"])

    def _player_ids(self, lineup: LineupResult) -> list[str]:
        """A lineup's player IDs, lowest first: the lineup that sorts first holds the lowest IDs."""
        return sorted(str(entry["Name"]) for entry in lineup["Lineup"])

    def _next_best(
        self, found: list[LineupResult], diversity_rows: list[DiversityRow], floor_salary: Refinement
    ) -> LineupResult | None:
        """The best-scoring lineup at or above the salary floor that is not one of `found`."""

        def exclude_found(selected_players):
            floor_salary(selected_players)
            for index, lineup in enumerate(found):
                names = self._player_ids(lineup)
                self.prob += (
                    self._selected_count(selected_players, names) <= len(names) - 1,
                    f"Other tied lineup {index}",
                )

        return self._solve_with(diversity_rows, exclude_found)

    def _walk_player_ids(
        self, best: LineupResult, diversity_rows: list[DiversityRow], pin_ties: Refinement
    ) -> LineupResult:
        """The same choice as `_prefer_lowest_player_ids`, at one solve per player at most.

        Walks players in ID order, keeping each one that some tied lineup can still include.
        Player IDs compare as strings by code point; for ASCII/BMP IDs that is the same order as
        the browser solver's UTF-16 comparison.
        """
        names = {player["Name"] for player in best["Lineup"]}
        kept: list[str] = []
        for player in sorted(self.players, key=str):
            if len(kept) == len(names):
                break
            if player in names:
                kept.append(player)
                continue
            if not self._is_candidate(player):
                continue

            def require_players(selected_players, required=(*kept, player)):
                pin_ties(selected_players)
                for index, required_player in enumerate(required):
                    self.prob += (self._selected_count(selected_players, [required_player]) >= 1, f"Keep {index}")

            alternative = self._solve_with(diversity_rows, require_players)
            if alternative is not None:
                best = alternative
                names = {entry["Name"] for entry in best["Lineup"]}
                kept.append(player)
        return best

    # Helper methods
    def create_decision_variables(self):
        """One binary variable per player who could be in the lineup.

        A required player with a salary but no positive metric gets one too: they fill no slot
        and are not reported, but their salary counts against the cap.
        """
        return {
            player: self.prob.add_variable(f"player_{index}", 0, 1, pl.LpInteger)
            for index, (player, data) in enumerate(self.players.items())
            if data["DK Salary"] and (self._is_candidate(player) or player in self.required_players)
        }

    def define_required_players_constraint(self, selected_players):
        """Ensure that required players are included in the lineup."""
        for index, player in enumerate(self.required_players):
            self.prob += (
                self._selected_count(selected_players, [player]) >= 1,
                f"Required player {index}",
            )

    def define_slot_constraints(self, selected_players):
        """Fill every slot: the right number of candidates, seatable in the slots."""
        eligible = {p: self._eligible_slots(p) for p in selected_players if self._is_candidate(p)}
        total = sum(self.positions_constraints.values())
        self.prob += (self._selected_count(selected_players, eligible) == total, "Roster size")
        for index, (players, limit) in enumerate(slot_limits(eligible, self.positions_constraints)):
            self.prob += (self._selected_count(selected_players, players) <= limit, f"Slot limit {index}")

    def _eligible_slots(self, player: str) -> frozenset[str]:
        return eligible_slots(self.players[player]["DK Position"])

    def _diversity_row(self, lineup, min_lineup_diff, lineup_index) -> DiversityRow:
        lineup_player_names = frozenset(player["Name"] for player in lineup["Lineup"])
        max_overlap = len(lineup_player_names) - min_lineup_diff
        return DiversityRow(lineup_player_names, max_overlap, f"Top lineup diversity {lineup_index + 1}")

    def define_budget_constraint(self, selected_players):
        total_salary = pl.lpSum(self._salary(p) * var for p, var in selected_players.items())
        self.prob += (total_salary <= SALARY_CAP, "Budget Constraint")

    def define_objective(self, selected_players):
        # Use the selected scoring metric for optimization, ignoring players with a zero metric
        self.prob += (self._score_expression(selected_players), "Total Points")

    def solve_problem(self):
        # No relative gap: HiGHS's default (1e-4) may stop 0.027 points short at 270 points,
        # and the tie-break needs the true next best lineup.
        self.solve_stats = self.prob.solve(pl.HiGHS(msg=False, gapRel=0))

    def _log_non_optimal(self, as_error: bool, expect_infeasible: bool) -> None:
        status = self.solve_stats.status
        if as_error:
            self.logger.error("Optimization did not find an optimal solution.")
        elif not (expect_infeasible and status == pl.LpSolveStatus.Infeasible):
            self.logger.debug("Optimization solve status=%s", status.name)

    def _lineup_entry(self, player: str, slot: str) -> dict:
        player_data = self.players[player]
        try:
            minutes = float(player_data.get("Minutes", 0.0))
        except (TypeError, ValueError):
            minutes = 0.0
        return {
            "Name": player,
            "Position": slot,
            "Team": player_data.get("Team", ""),
            "Salary": self._salary(player),
            self.scoring_metric: self._metric(player),  # Use scoring metric as key
            "Minutes": minutes,
        }

    def extract_optimal_lineup(
        self, selected_players, *, log_non_optimal: bool = True, expect_infeasible: bool = False
    ) -> LineupResult | None:
        optimal_players = []
        if self.solve_stats.status == pl.LpSolveStatus.Optimal:
            total_points = 0
            total_salary = 0

            picked = {
                player: self._eligible_slots(player)
                for player, var in selected_players.items()
                if _is_selected(var) and self._is_candidate(player)
            }
            slots = assign_slots(picked, self.positions_constraints)
            for player in picked:
                entry = self._lineup_entry(player, slots[player])
                optimal_players.append(entry)
                total_points += self._metric(player)
                total_salary += self._salary(player)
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
            self._log_non_optimal(log_non_optimal, expect_infeasible)
            return None
