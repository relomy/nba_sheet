from __future__ import annotations

from nba_sheet.services.notification_settings import DEFAULT_NOTIFICATION_SETTINGS, TopNNotificationSettings
from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
)
from nba_sheet.services.types import EtrTopNAnalysis, TopNStructureSnapshot
from tests.lineup_notification_helpers import assert_code_block_lines_fit_budget
from tests.topn_structure_helpers import make_analysis, make_exposure


def _snapshot(
    players: list[tuple[str, int]],
    *,
    requested_count: int = 5,
    found_count: int = 5,
    must_have_min_appearances: int = 3,
) -> TopNStructureSnapshot:
    exposures = [
        make_exposure(name, "AAA", "PG", appearances, 100.0, 50.0 - index)
        for index, (name, appearances) in enumerate(players)
    ]
    analysis: EtrTopNAnalysis = make_analysis(
        requested_count=requested_count,
        found_count=found_count,
        must_have_min_appearances=must_have_min_appearances,
        exposures=exposures,
    )
    return build_topn_structure_snapshot(analysis)


def _head(
    snapshot: TopNStructureSnapshot,
    previous: TopNStructureSnapshot | None = None,
    *,
    settings: TopNNotificationSettings = DEFAULT_NOTIFICATION_SETTINGS.topn,
) -> list[str]:
    """Header and tier lines: the whole diff block, since identical snapshots have no movers."""
    diff = diff_topn_structure_snapshots(snapshot, snapshot, exposure_move_threshold=20.0)
    message = render_topn_structure_message(snapshot, diff, previous_snapshot=previous, settings=settings)
    lines = message.splitlines()
    assert lines[0] == "```diff"
    assert lines[-1] == "```"
    assert_code_block_lines_fit_budget(message)
    return lines[1:-1]


def test_header_and_tiers_use_last_names_joined_without_spaces() -> None:
    snapshot = _snapshot(
        [
            ("Giannis Greek", 5),
            ("Kawhi Leonard", 5),
            ("Anthony Davis", 5),
            ("Darius Garland", 5),
            ("Devin Dunn", 4),
            ("Jaren Jerome", 2),
        ],
        must_have_min_appearances=4,
    )

    assert _head(snapshot) == [
        "Top-5 · 5/5 · min diff 2",
        "CORE Greek·Leonard·Davis·Garland",
        "MUST Dunn",
        "POOL Jerome",
    ]


def test_header_shows_found_below_requested() -> None:
    snapshot = _snapshot([("Giannis Greek", 4)], requested_count=5, found_count=3, must_have_min_appearances=4)

    assert _head(snapshot) == ["Top-5 · 3/5 · min diff 2", "MUST Greek"]


def test_empty_tiers_are_left_out() -> None:
    snapshot = _snapshot([("Alpha Alpha", 1)])

    assert _head(snapshot) == ["Top-5 · 5/5 · min diff 2"]


def test_tier_line_wraps_with_five_character_indent() -> None:
    names = ["Jerome", "Wagner", "Barrett", "Diabate", "Green", "Schroder"]
    snapshot = _snapshot([(f"First {name}", 2) for name in names])

    assert _head(snapshot) == [
        "Top-5 · 5/5 · min diff 2",
        "POOL Jerome·Wagner·Barrett·Diabate",
        "     Green·Schroder",
    ]


def test_promotion_and_demotion_markers_follow_the_name() -> None:
    previous = _snapshot([("Devin Dunn", 4), ("Rita Rose", 2), ("Sam Same", 4)], must_have_min_appearances=4)
    snapshot = _snapshot([("Devin Dunn", 2), ("Rita Rose", 4), ("Sam Same", 4)], must_have_min_appearances=4)

    assert _head(snapshot, previous) == [
        "Top-5 · 5/5 · min diff 2",
        "MUST Rose ▲·Same",
        "POOL Dunn ▼",
    ]


def test_name_cap_keeps_plus_more_note() -> None:
    snapshot = _snapshot([(f"First Name{i}", 2) for i in range(1, 6)])

    assert _head(snapshot, settings=TopNNotificationSettings(tier_max_names=3)) == [
        "Top-5 · 5/5 · min diff 2",
        "POOL Name1·Name2·Name3·+2 more",
    ]


def test_a_player_hidden_by_the_name_cap_does_not_disambiguate_a_shown_one() -> None:
    snapshot = _snapshot(
        [("Kenrich Williams", 5), ("Jaren Jerome", 5), ("Patrick Williams", 5)],
        must_have_min_appearances=4,
    )

    assert _head(snapshot, settings=TopNNotificationSettings(tier_max_names=2))[1] == "CORE Williams·Jerome·+1 more"
