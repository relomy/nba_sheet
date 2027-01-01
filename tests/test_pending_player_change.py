"""A change to locked or ignored players stays pending until an ETR lineup is solved with it."""

import logging
from typing import Any

import pytest

from tests.pending_change_helpers import Pi, minutes

CHANGED = ["Player A"]
BOTH = ["Player A", "Player B"]
NEXT_AFTERNOON = 19 * 60  # minutes after START: 1 PM Eastern the next day, when ETR may be contacted again


@pytest.fixture
def pi(tmp_path, monkeypatch) -> Pi:
    """A Pi that has solved a lineup with no constraints, and then gets a player to ignore."""
    pi = Pi(tmp_path, monkeypatch)
    pi.run(minutes(0))
    pi.sheet.ignored = list(CHANGED)
    return pi


def _no_etr_solve_since(pi: Pi, solves: int) -> bool:
    return len(pi.solves) == solves and "notify" not in pi.runs


def test_a_change_inside_the_fetch_interval_is_solved_from_the_fresh_cache(pi):
    pi.run(minutes(5))

    assert pi.solves == [[], CHANGED]
    assert pi.etr.gets == 1
    assert "write_etr" not in pi.runs  # the Sheet already holds the cached table

    pi.run(minutes(10))

    assert _no_etr_solve_since(pi, 2)


def test_a_change_during_a_cooldown_is_solved_from_the_fresh_cache(pi):
    pi.start_cooldown(minutes(20))

    pi.run(minutes(21))

    assert pi.solves == [[], CHANGED]
    assert pi.etr.gets == 1


def test_a_change_made_with_a_stale_cache_is_solved_by_the_next_run_that_has_etr_data(pi):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))
    assert pi.solves == [[]]

    pi.run(minutes(75))

    assert _no_etr_solve_since(pi, 1)  # nothing to solve it with, so the run does no work

    pi.run(minutes(130))  # the cooldown has ended; ETR answers with the same update time

    assert pi.etr.gets == 2
    assert pi.solves == [[], CHANGED]


def test_a_flabs_update_leaves_the_change_pending(pi):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))

    pi.flabs_at = minutes(72)
    pi.run(minutes(75))

    assert "notify" in pi.runs
    assert pi.solves == [[]]

    pi.run(minutes(80))

    assert _no_etr_solve_since(pi, 1)

    pi.run(minutes(130))

    assert pi.solves == [[], CHANGED]


def test_a_change_with_no_lineup_waits_for_something_new(pi):
    pi.solvable = False
    pi.run(minutes(5))
    assert pi.solves == [[], CHANGED]

    pi.run(minutes(20))  # ETR answers with the same update time

    assert pi.etr.gets == 2
    assert _no_etr_solve_since(pi, 2)

    pi.publish(minutes(30))
    pi.run(minutes(35))

    assert pi.solves == [[], CHANGED, CHANGED]


def test_a_change_with_no_lineup_is_tried_again_after_another_change(pi):
    pi.solvable = False
    pi.run(minutes(5))
    pi.solvable = True
    pi.sheet.ignored = ["Player A", "Player B"]

    pi.run(minutes(10))

    assert pi.solves == [[], CHANGED, ["Player A", "Player B"]]


def test_a_run_without_etr_data_does_not_undo_a_solve_that_finished_while_it_ran(pi):
    def flabs_while_another_run_solves(*_args: Any, **_kwargs: Any):
        pi.run(minutes(130))
        return {}, pi.flabs_at

    pi.start_cooldown(minutes(65))
    pi.run(minutes(70), fetch_flabs_data=flabs_while_another_run_solves)
    assert pi.solves == [[], CHANGED]

    pi.run(minutes(150))  # has ETR data, so it would solve a change that was still pending

    assert pi.etr.gets == 3
    assert _no_etr_solve_since(pi, 2)


def test_two_runs_that_pick_up_one_change_settle_it(pi):
    def solve_while_another_run_starts(*args: Any):
        pi.run(minutes(7))
        return pi._optimize(*args)

    pi.run(minutes(5), optimize_lineups=solve_while_another_run_starts)
    assert pi.solves == [[], CHANGED, CHANGED]

    pi.run(minutes(10))

    assert _no_etr_solve_since(pi, 3)


def test_a_change_after_the_last_game_starts_waits_for_the_next_days_projections(pi):
    pi.sheet.ignored = []
    pi.publish(minutes(290))
    pi.run(minutes(295))  # the last game starts at minute 300, and this leaves a fresh cache
    pi.sheet.ignored = list(CHANGED)

    pi.run(minutes(302))

    assert pi.solves == [[], []]

    pi.run(minutes(308))

    assert _no_etr_solve_since(pi, 2)

    pi.publish(minutes(NEXT_AFTERNOON))
    pi.run(minutes(NEXT_AFTERNOON + 5))

    assert pi.solves == [[], [], CHANGED]


def test_a_change_waiting_overnight_is_not_solved_from_yesterdays_table(pi):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))

    pi.run(minutes(NEXT_AFTERNOON))  # ETR still serves the same table

    assert pi.etr.gets == 2
    assert _no_etr_solve_since(pi, 1)

    pi.publish(minutes(NEXT_AFTERNOON + 10))
    pi.run(minutes(NEXT_AFTERNOON + 20))

    assert pi.solves == [[], CHANGED]


def test_a_change_is_not_solved_from_a_cache_that_holds_yesterdays_table(pi):
    pi.sheet.ignored = []
    pi.flabs_at = minutes(NEXT_AFTERNOON - 5)
    pi.run(minutes(NEXT_AFTERNOON))  # a FantasyLabs update caches the table ETR still serves
    pi.sheet.ignored = list(CHANGED)

    pi.run(minutes(NEXT_AFTERNOON + 5))

    assert pi.solves == [[], []]

    pi.publish(minutes(NEXT_AFTERNOON + 10))
    pi.run(minutes(NEXT_AFTERNOON + 20))

    assert pi.solves == [[], [], CHANGED]


def test_an_unreadable_cache_counts_as_no_cache(pi):
    pi.break_cache(minutes(4))

    pi.run(minutes(5))

    assert pi.solves == [[]]

    pi.run(minutes(20))

    assert pi.solves == [[], CHANGED]


def test_a_reverted_change_that_had_no_lineup_is_solved_again(pi):
    pi.solvable = False
    pi.run(minutes(5))
    pi.solvable = True
    pi.start_cooldown(minutes(66))
    pi.sheet.ignored = []
    pi.run(minutes(67))  # the cache is too old by now

    pi.run(minutes(130))

    assert pi.solves == [[], CHANGED, []]


def test_a_change_reverted_before_it_was_solved_leaves_nothing_pending(pi):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))
    pi.sheet.ignored = []
    pi.run(minutes(75))

    pi.run(minutes(130))

    assert _no_etr_solve_since(pi, 1)


def test_a_second_change_while_one_is_pending_is_solved_once_with_both(pi):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))
    pi.sheet.ignored = list(BOTH)
    pi.run(minutes(75))

    pi.run(minutes(130))

    assert pi.solves == [[], BOTH]


def test_a_forced_run_solves_a_change_that_had_no_lineup(pi):
    pi.solvable = False
    pi.run(minutes(5))
    pi.solvable = True

    pi.run(minutes(7), force_update=True)

    assert pi.solves == [[], CHANGED, CHANGED]


def test_a_run_that_skips_a_pending_change_says_so_once(pi, caplog):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))
    caplog.set_level(logging.INFO)
    caplog.clear()

    pi.run(minutes(75))

    assert caplog.text.count("still waiting for an ETR lineup") == 1
    assert "no ignored/required player changes" not in caplog.text


def test_a_pending_change_solved_from_the_cache_logs_the_cache_once(pi, caplog):
    pi.start_cooldown(minutes(65))
    pi.run(minutes(70))
    pi.age_cache(minutes(74))  # as if an overlapping run had just written it
    caplog.set_level(logging.INFO)
    caplog.clear()

    pi.run(minutes(75))

    assert pi.solves == [[], CHANGED]
    assert caplog.text.count("Using cached ETR projections") == 1
