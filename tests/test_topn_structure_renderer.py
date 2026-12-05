from __future__ import annotations

from nba_sheet.services.notification_settings import TopNNotificationSettings
from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
)
from nba_sheet.services.types import EtrTopNAnalysis
from tests.topn_structure_helpers import make_analysis, make_exposure


def test_renderer_sections_and_notation() -> None:
    previous = build_topn_structure_snapshot(
        make_analysis(
            requested_count=5,
            must_have_min_appearances=4,
            exposures=[
                make_exposure("Collin Sexton", "CHI", "SG", 4, 80.0, 35.0),
                make_exposure("Tre Jones", "CHI", "PG", 4, 80.0, 24.0),
                make_exposure("Kobe Brown", "IND", "SF", 2, 40.0, 20.0),
            ],
        )
    )
    snapshot = build_topn_structure_snapshot(
        make_analysis(
            found_count=4,
            requested_count=5,
            min_lineup_diff=3,
            must_have_min_appearances=4,
            exposures=[
                make_exposure("Collin Sexton", "CHI", "SG", 5, 100.0, 35.0),
                make_exposure("Jayson Tatum", "BOS", "PF", 4, 80.0, 50.0),
                make_exposure("Tre Jones", "CHI", "PG", 2, 40.0, 24.0),
                make_exposure("Kobe Brown", "IND", "SF", 2, 40.0, 20.0),
            ],
        )
    )
    diff = diff_topn_structure_snapshots(previous, snapshot, exposure_move_threshold=20.0)
    message = render_topn_structure_message(snapshot, diff, previous_snapshot=previous)

    assert message.splitlines() == [
        "```diff",
        "Top-5 · 4/5 · min diff 3",
        "CORE Sexton ▲",
        "MUST Tatum",
        "POOL Jones ▼·Brown",
        "+ Tatum  BOS PF ■■■■□ 0→4",
        "+ Sexton CHI SG ■■■■■ 4→5",
        "- Jones  CHI PG ■■□□□ 4→2",
        "```",
    ]


def test_renderer_empty_tiers_are_left_out() -> None:
    snapshot = build_topn_structure_snapshot(
        make_analysis(
            requested_count=5,
            must_have_min_appearances=4,
            exposures=[
                make_exposure("Alpha", "A", "PG", 1, 20.0, 10.0),
            ],
        )
    )
    previous = build_topn_structure_snapshot(make_analysis(exposures=[]))
    diff = diff_topn_structure_snapshots(previous, snapshot, exposure_move_threshold=30.0)
    message = render_topn_structure_message(snapshot, diff, previous_snapshot=previous)

    assert message.splitlines() == [
        "```diff",
        "Top-5 · 5/5 · min diff 2",
        "- Alpha A PG ■□□□□ 4→1",
        "```",
    ]


def test_renderer_missing_team_position_uses_fallback_placeholders() -> None:
    previous = build_topn_structure_snapshot(
        make_analysis(
            exposures=[
                make_exposure("Mystery Player", "", "", 0, 0.0, 12.0),
            ]
        )
    )
    snapshot = build_topn_structure_snapshot(
        make_analysis(
            exposures=[
                make_exposure("Mystery Player", "", "", 2, 40.0, 12.0),
            ]
        )
    )
    diff = diff_topn_structure_snapshots(previous, snapshot, exposure_move_threshold=20.0)
    message = render_topn_structure_message(snapshot, diff, previous_snapshot=previous)

    assert message.splitlines() == [
        "```diff",
        "Top-5 · 5/5 · min diff 2",
        "POOL Player",
        "+ Player --- ? ■■□□□ 0→2",
        "```",
    ]


def test_renderer_tie_cutoff_respects_hard_cap_and_omitted_suffix() -> None:
    def seven(appearances: int) -> EtrTopNAnalysis:
        return make_analysis(
            exposures=[make_exposure(name, "", "", appearances, appearances * 20.0, 10.0) for name in "ABCDEFG"]
        )

    previous = build_topn_structure_snapshot(seven(0))
    snapshot = build_topn_structure_snapshot(seven(1))
    diff = diff_topn_structure_snapshots(previous, snapshot, exposure_move_threshold=5.0)
    message = render_topn_structure_message(
        snapshot,
        diff,
        previous_snapshot=previous,
        settings=TopNNotificationSettings(movers_count=5, movers_hard_cap=5),
    )

    assert message.splitlines() == [
        "```diff",
        "Top-5 · 5/5 · min diff 2",
        "+ A --- ? ■□□□□ 0→1",
        "+ B --- ? ■□□□□ 0→1",
        "+ C --- ? ■□□□□ 0→1",
        "+ D --- ? ■□□□□ 0→1",
        "+ E --- ? ■□□□□ 0→1",
        "(+2 tied)",
        "```",
    ]


def test_renderer_movers_align_columns() -> None:
    previous = build_topn_structure_snapshot(
        make_analysis(
            exposures=[
                make_exposure("Wendell Carter Jr", "ORL", "C", 5, 100.0, 30.0),
                make_exposure("Darius Queen", "NOP", "PF", 0, 0.0, 20.0),
                make_exposure("Anthony Edwards", "MIN", "PG/SG", 1, 20.0, 35.0),
            ]
        )
    )
    snapshot = build_topn_structure_snapshot(
        make_analysis(
            exposures=[
                make_exposure("Wendell Carter Jr", "ORL", "C", 2, 40.0, 30.0),
                make_exposure("Darius Queen", "NOP", "PF", 5, 100.0, 20.0),
                make_exposure("Anthony Edwards", "MIN", "PG/SG", 4, 80.0, 35.0),
            ]
        )
    )
    diff = diff_topn_structure_snapshots(previous, snapshot, exposure_move_threshold=20.0)
    message = render_topn_structure_message(snapshot, diff, previous_snapshot=previous)

    assert message.splitlines() == [
        "```diff",
        "Top-5 · 5/5 · min diff 2",
        "CORE Queen",
        "MUST Edwards",
        "POOL Carter ▼",
        "+ Queen   NOP PF    ■■■■■ 0→5",
        "+ Edwards MIN PG/SG ■■■■□ 1→4",
        "- Carter  ORL C     ■■□□□ 5→2",
        "```",
    ]
