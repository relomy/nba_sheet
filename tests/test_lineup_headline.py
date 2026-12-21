"""The lineup notification headline: first line, ``-#`` data-age subtext, and when 🚨 appears."""

from __future__ import annotations

from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.types import LineupEntry
from tests.clock_lock import FIXED_NOW
from tests.lineup_notification_helpers import lineup_entry
from tests.typed_fixtures import lineup_change

ETR = "ETR DK Points"
AVERAGED = "Averaged DK Points"
POSITIONS = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]


def _lineup(metric: str, players: list[tuple[str, float]]) -> list[LineupEntry]:
    return [
        lineup_entry(metric, name, POSITIONS[index], points, team="T", salary=5000)
        for index, (name, points) in enumerate(players)
    ]


def _render(
    old: list[LineupEntry], new: list[LineupEntry], *, metric: str = ETR, same_as_etr: bool = False
) -> list[str]:
    old_names = {entry["Name"] for entry in old}
    new_names = {entry["Name"] for entry in new}
    change = {
        "metric": metric,
        "added": [entry for entry in new if entry["Name"] not in old_names],
        "removed": [entry for entry in old if entry["Name"] not in new_names],
        "new_lineup": new,
        "old_lineup": old,
        "same_as_etr": same_as_etr,
    }
    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    return message.split("\n```diff\n", 1)[0].split("\n")


def test_small_change_has_no_alert() -> None:
    old = _lineup(ETR, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(ETR, [("Ann Alpha", 30.0), ("Cal Gamma", 27.0)])

    assert _render(old, new) == [
        "**ETR Opto** · 1 swap ↗ 57.0 (+2.0)",
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a",
    ]


def test_total_change_of_five_points_raises_the_alert() -> None:
    old = _lineup(ETR, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(ETR, [("Ann Alpha", 30.0), ("Cal Gamma", 30.0)])

    assert _render(old, new)[0] == "🚨 **ETR Opto** · 1 swap ↗ 60.0 (+5.0)"


def test_total_change_that_rounds_to_five_raises_the_alert() -> None:
    old = _lineup(ETR, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(ETR, [("Ann Alpha", 30.0), ("Cal Gamma", 29.96)])

    assert _render(old, new)[0] == "🚨 **ETR Opto** · 1 swap ↗ 60.0 (+5.0)"


def test_total_that_went_down_uses_the_down_arrow() -> None:
    old = _lineup(ETR, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(ETR, [("Ann Alpha", 30.0), ("Cal Gamma", 22.5)])

    assert _render(old, new)[0] == "**ETR Opto** · 1 swap ↘ 52.5 (−2.5)"


def test_large_drop_raises_the_alert() -> None:
    old = _lineup(ETR, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(ETR, [("Ann Alpha", 30.0), ("Cal Gamma", 19.0)])

    assert _render(old, new)[0] == "🚨 **ETR Opto** · 1 swap ↘ 49.0 (−6.0)"


def test_rebuild_raises_the_alert_and_gives_the_swap_count_instead_of_names() -> None:
    old = _lineup(ETR, [(f"Old Oldman{i}", 10.0) for i in range(4)])
    new = _lineup(ETR, [(f"New Newman{i}", 10.1) for i in range(4)])

    assert _render(old, new) == [
        "🚨 **ETR Opto** · 4 swaps ↗ 40.4 (+0.4)",
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a",
    ]


def test_three_swaps_are_not_a_rebuild() -> None:
    old = _lineup(ETR, [(f"Old Oldman{i}", 10.0) for i in range(3)])
    new = _lineup(ETR, [(f"New Newman{i}", 10.1) for i in range(3)])

    assert _render(old, new)[0] == "**ETR Opto** · 3 swaps ↗ 30.3 (+0.3)"


def test_first_message_with_no_old_lineup_is_not_a_rebuild() -> None:
    new = _lineup(ETR, [(f"New Newman{i}", 10.0) for i in range(8)])

    assert _render([], new) == ["**ETR Opto** 80.0", "-# ETR n/a · FL n/a"]


def test_long_swap_list_collapses_into_a_count_to_keep_the_headline_short() -> None:
    old = _lineup(ETR, [("Ann Alpha", 10.0), ("Bob Beta", 10.0), ("Cal Gamma", 10.0)])
    new = _lineup(
        ETR,
        [("Nickeil Alexander-Walker", 10.1), ("Shai Gilgeous-Alexander", 10.1), ("Giannis Antetokounmpo", 10.1)],
    )

    headline = _render(old, new)[0]

    assert headline == "**ETR Opto** · 3 swaps ↗ 30.3 (+0.3)"
    assert len(headline) <= 60


def test_headline_counts_swaps_without_repeating_player_names() -> None:
    old = _lineup(ETR, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(ETR, [("Ann Alpha", 30.0), ("Jalen Williams", 26.0)])
    new.append(lineup_entry(ETR, "Kyle Williams", "PF", 20.0, team="T", salary=5000))

    assert _render(old, new)[0] == "🚨 **ETR Opto** · 2 swaps ↗ 76.0 (+21.0)"


def test_averaged_same_as_etr_message_uses_the_headline() -> None:
    old = _lineup(AVERAGED, [("Ann Alpha", 30.0), ("Bob Beta", 25.0)])
    new = _lineup(AVERAGED, [("Ann Alpha", 30.0), ("Cal Gamma", 27.0)])
    change = {
        "metric": AVERAGED,
        "added": [new[1]],
        "removed": [old[1]],
        "new_lineup": new,
        "old_lineup": old,
        "same_as_etr": True,
    }

    assert generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW) == [
        (
            "**ETR/FL Averaged Opto** · 1 swap ↗ 57.0 (+2.0)\n"
            "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a\n"
            "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."
        )
    ]


def test_averaged_first_message_same_as_etr_is_not_a_rebuild() -> None:
    new = _lineup(AVERAGED, [(f"New Newman{i}", 10.0) for i in range(5)])
    change = {
        "metric": AVERAGED,
        "added": new,
        "removed": [],
        "new_lineup": new,
        "old_lineup": [],
        "same_as_etr": True,
    }

    assert generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW) == [
        (
            "**ETR/FL Averaged Opto** 50.0\n"
            "-# ETR n/a · FL n/a\n"
            "Note: ETR/FL averaged lineup is the same as ETR (players + salary)."
        )
    ]
