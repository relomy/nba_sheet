from __future__ import annotations

from nba_sheet.services.notification_settings import DEFAULT_NOTIFICATION_SETTINGS, TopNNotificationSettings
from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
)
from nba_sheet.services.types import EtrExposureRow, TopNStructureSnapshot
from tests.lineup_notification_helpers import assert_code_block_lines_fit_budget
from tests.topn_structure_helpers import make_analysis

# (name, team, position, appearances)
Player = tuple[str, str, str, int]


def _snapshot(
    players: list[Player],
    *,
    requested_count: int = 5,
    found_count: int | None = None,
) -> TopNStructureSnapshot:
    found = requested_count if found_count is None else found_count
    exposures: list[EtrExposureRow] = [
        {
            "name": name,
            "team": team,
            "position": position,
            "appearances": appearances,
            "exposure_pct": round(appearances / found * 100.0, 1),
            "avg_points": 50.0 - index,
        }
        for index, (name, team, position, appearances) in enumerate(players)
    ]
    return build_topn_structure_snapshot(
        make_analysis(
            requested_count=requested_count,
            found_count=found,
            must_have_min_appearances=requested_count,
            exposures=exposures,
        )
    )


def _render(
    previous: TopNStructureSnapshot,
    current: TopNStructureSnapshot,
    *,
    settings: TopNNotificationSettings = DEFAULT_NOTIFICATION_SETTINGS.topn,
) -> list[str]:
    diff = diff_topn_structure_snapshots(previous, current, exposure_move_threshold=10.0)
    message = render_topn_structure_message(current, diff, previous_snapshot=previous, settings=settings)
    assert_code_block_lines_fit_budget(message)
    lines = message.splitlines()
    assert lines[0] == "```diff"
    assert lines[-1] == "```"
    return lines[1:-1]


def test_risers_and_fallers_are_diff_rows_with_squares_and_counts() -> None:
    previous = _snapshot(
        [
            ("Jaren Jerome", "MEM", "PG/SG", 1),
            ("Max Schroder", "CHA", "PG", 0),
            ("Kenny Oubre Jr", "IND", "SG", 2),
        ]
    )
    current = _snapshot(
        [
            ("Jaren Jerome", "MEM", "PG/SG", 3),
            ("Max Schroder", "CHA", "PG", 2),
            ("Kenny Oubre Jr", "IND", "SG", 0),
        ]
    )

    assert _render(previous, current) == [
        "Top-5 · 5/5 · min diff 2",
        "POOL Jerome·Schroder",
        "+ Jerome   MEM PG/SG ■■■□□ 1→3",
        "+ Schroder CHA PG    ■■□□□ 0→2",
        "- Oubre    IND SG    □□□□□ 2→0",
    ]


def test_tied_movers_left_out_get_a_tied_note() -> None:
    previous = _snapshot([(f"First {name}", "AAA", "PG", 0) for name in "ABCDEFG"])
    current = _snapshot([(f"First {name}", "AAA", "PG", 2) for name in "ABCDEFG"])

    lines = _render(previous, current, settings=TopNNotificationSettings(movers_count=5, movers_hard_cap=5))

    assert lines[-6:] == [
        "+ A AAA PG ■■□□□ 0→2",
        "+ B AAA PG ■■□□□ 0→2",
        "+ C AAA PG ■■□□□ 0→2",
        "+ D AAA PG ■■□□□ 0→2",
        "+ E AAA PG ■■□□□ 0→2",
        "(+2 tied)",
    ]


def test_tied_movers_are_ordered_by_after_count_then_name() -> None:
    names = ["Ann", "Bob", "Cal", "Dan"]
    previous = _snapshot(
        [(f"First {name}", "AAA", "PG", before) for name, before in zip(names, (0, 2, 1, 1), strict=False)]
    )
    current = _snapshot(
        [(f"First {name}", "AAA", "PG", after) for name, after in zip(names, (2, 4, 3, 3), strict=False)]
    )

    assert _render(previous, current)[-4:] == [
        "+ Bob AAA PG ■■■■□ 2→4",
        "+ Cal AAA PG ■■■□□ 1→3",
        "+ Dan AAA PG ■■■□□ 1→3",
        "+ Ann AAA PG ■■□□□ 0→2",
    ]


def test_requested_above_five_scales_squares_and_shows_k_of_n() -> None:
    previous = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 6), ("Kenny Oubre", "IND", "SG", 8)], requested_count=20)
    current = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 12), ("Kenny Oubre", "IND", "SG", 0)], requested_count=20)

    assert _render(previous, current)[-2:] == [
        "+ Jerome MEM PG/SG ■■■□□ 6→12/20",
        "- Oubre  IND SG    □□□□□ 8→0/20",
    ]


def test_found_below_requested_still_counts_out_of_requested_lineups() -> None:
    previous = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 0)], requested_count=5, found_count=3)
    current = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 2)], requested_count=5, found_count=3)

    assert _render(previous, current) == [
        "Top-5 · 3/5 · min diff 2",
        "POOL Jerome",
        "+ Jerome MEM PG/SG ■■□□□ 0→2",
    ]


def test_found_below_requested_above_five_still_shows_five_squares_and_k_of_requested() -> None:
    previous = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 0)], requested_count=20, found_count=5)
    current = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 3)], requested_count=20, found_count=5)

    assert _render(previous, current)[-1] == "+ Jerome MEM PG/SG ■□□□□ 0→3/20"


def test_requested_below_five_gets_one_square_per_requested_lineup() -> None:
    previous = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 0)], requested_count=3)
    current = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 2)], requested_count=3)

    assert _render(previous, current)[-1] == "+ Jerome MEM PG/SG ■■□ 0→2"


def test_squares_round_half_up_so_they_grow_with_the_count() -> None:
    players = [(f"First {name}", "AAA", "PG", count) for name, count in zip("ABCD", (2, 6, 10, 14), strict=True)]
    previous = _snapshot([(name, team, pos, 0) for name, team, pos, _ in players], requested_count=20)
    current = _snapshot(players, requested_count=20)

    assert _render(previous, current, settings=TopNNotificationSettings(movers_count=4))[-4:] == [
        "+ D AAA PG ■■■■□ 0→14/20",
        "+ C AAA PG ■■■□□ 0→10/20",
        "+ B AAA PG ■■□□□ 0→6/20",
        "+ A AAA PG ■□□□□ 0→2/20",
    ]


def test_before_count_is_the_baseline_appearances_not_a_rounded_percentage() -> None:
    previous = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 7)], requested_count=20, found_count=17)
    current = _snapshot([("Jaren Jerome", "MEM", "PG/SG", 15)], requested_count=20, found_count=17)

    assert _render(previous, current)[-1] == "+ Jerome MEM PG/SG ■■■■□ 7→15/20"


def test_long_last_name_is_truncated_to_fit_the_line_budget() -> None:
    previous = _snapshot([("Giannis Nwankwo-Onyekachukwu", "MIL", "PF/C", 0)], requested_count=20)
    current = _snapshot([("Giannis Nwankwo-Onyekachukwu", "MIL", "PF/C", 12)], requested_count=20)

    assert _render(previous, current)[-1] == "+ Nwankwo-Onye… MIL PF/C ■■■□□ 0→12/20"


def _williams_message(first: str, second: str) -> list[str]:
    previous = _snapshot([(first, "OKC", "SG", 5), (second, "CHI", "SF", 0)])
    current = _snapshot([(first, "OKC", "SG", 5), (second, "CHI", "SF", 2)])
    return _render(previous, current)


def test_players_sharing_a_last_name_get_first_initials_across_tiers_and_movers() -> None:
    assert _williams_message("Kenrich Williams", "Patrick Williams") == [
        "Top-5 · 5/5 · min diff 2",
        "CORE K.Williams",
        "POOL P.Williams",
        "+ P.Williams CHI SF ■■□□□ 0→2",
    ]


def test_players_sharing_a_last_name_and_initial_get_full_first_names_across_tiers_and_movers() -> None:
    assert _williams_message("Jalen Williams", "Jaylin Williams") == [
        "Top-5 · 5/5 · min diff 2",
        "CORE Jalen Williams",
        "POOL Jaylin Williams",
        "+ Jaylin Williams CHI SF ■■□□□ 0→2",
    ]


def test_disambiguated_full_name_is_truncated_to_the_line_budget_with_a_wide_tail() -> None:
    previous = _snapshot(
        [("Jalen Williams", "OKC", "SG", 8), ("Jaylin Williams", "CHI", "PF/C", 0)], requested_count=20
    )
    current = _snapshot(
        [("Jalen Williams", "OKC", "SG", 8), ("Jaylin Williams", "CHI", "PF/C", 12)], requested_count=20
    )

    assert _render(previous, current)[-1] == "+ Jaylin Willi… CHI PF/C ■■■□□ 0→12/20"
