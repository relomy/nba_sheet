"""Position-slot constraints for the lineup optimizer, split out of `optimizer.py`."""

import logging

import pulp as pl

from nba_sheet.services.projections.parsing import parse_metric


class PositionConstraintsMixin:
    """Adds the roster-slot constraints to `Optimizer`, which supplies these attributes."""

    players: dict
    scoring_metric: str
    positions_constraints: dict
    logger: logging.Logger
    prob: pl.LpProblem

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
