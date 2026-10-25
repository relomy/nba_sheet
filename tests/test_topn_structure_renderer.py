from __future__ import annotations

from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
)
from nba_sheet.services.types import EtrTopNAnalysis
from tests.topn_structure_helpers import _analysis


def test_renderer_sections_and_notation() -> None:
    previous = build_topn_structure_snapshot(
        _analysis(
            requested_count=5,
            must_have_min_appearances=4,
            exposures=[
                {
                    "name": "Collin Sexton",
                    "team": "CHI",
                    "position": "SG",
                    "appearances": 4,
                    "exposure_pct": 80.0,
                    "avg_points": 35.0,
                },
                {
                    "name": "Tre Jones",
                    "team": "CHI",
                    "position": "PG",
                    "appearances": 4,
                    "exposure_pct": 80.0,
                    "avg_points": 24.0,
                },
                {
                    "name": "Kobe Brown",
                    "team": "IND",
                    "position": "SF",
                    "appearances": 2,
                    "exposure_pct": 40.0,
                    "avg_points": 20.0,
                },
            ],
        )
    )
    snapshot = build_topn_structure_snapshot(
        _analysis(
            found_count=4,
            requested_count=5,
            min_lineup_diff=3,
            must_have_min_appearances=4,
            exposures=[
                {
                    "name": "Collin Sexton",
                    "team": "CHI",
                    "position": "SG",
                    "appearances": 5,
                    "exposure_pct": 100.0,
                    "avg_points": 35.0,
                },
                {
                    "name": "Jayson Tatum",
                    "team": "BOS",
                    "position": "PF",
                    "appearances": 4,
                    "exposure_pct": 80.0,
                    "avg_points": 50.0,
                },
                {
                    "name": "Tre Jones",
                    "team": "CHI",
                    "position": "PG",
                    "appearances": 2,
                    "exposure_pct": 40.0,
                    "avg_points": 24.0,
                },
                {
                    "name": "Kobe Brown",
                    "team": "IND",
                    "position": "SF",
                    "appearances": 2,
                    "exposure_pct": 40.0,
                    "avg_points": 20.0,
                },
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
        _analysis(
            requested_count=5,
            must_have_min_appearances=4,
            exposures=[
                {
                    "name": "Alpha",
                    "team": "A",
                    "position": "PG",
                    "appearances": 1,
                    "exposure_pct": 20.0,
                    "avg_points": 10.0,
                },
            ],
        )
    )
    previous = build_topn_structure_snapshot(_analysis(exposures=[]))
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
        _analysis(
            exposures=[
                {
                    "name": "Mystery Player",
                    "team": "",
                    "position": "",
                    "appearances": 0,
                    "exposure_pct": 0.0,
                    "avg_points": 12.0,
                },
            ]
        )
    )
    snapshot = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Mystery Player",
                    "team": "",
                    "position": "",
                    "appearances": 2,
                    "exposure_pct": 40.0,
                    "avg_points": 12.0,
                },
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
        return _analysis(
            exposures=[
                {
                    "name": name,
                    "team": "",
                    "position": "",
                    "appearances": appearances,
                    "exposure_pct": appearances * 20.0,
                    "avg_points": 10.0,
                }
                for name in "ABCDEFG"
            ]
        )

    previous = build_topn_structure_snapshot(seven(0))
    snapshot = build_topn_structure_snapshot(seven(1))
    diff = diff_topn_structure_snapshots(previous, snapshot, exposure_move_threshold=5.0)
    message = render_topn_structure_message(
        snapshot,
        diff,
        previous_snapshot=previous,
        topn_structure_movers_count=5,
        topn_structure_movers_hard_cap=5,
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
        _analysis(
            exposures=[
                {
                    "name": "Wendell Carter Jr",
                    "team": "ORL",
                    "position": "C",
                    "appearances": 5,
                    "exposure_pct": 100.0,
                    "avg_points": 30.0,
                },
                {
                    "name": "Darius Queen",
                    "team": "NOP",
                    "position": "PF",
                    "appearances": 0,
                    "exposure_pct": 0.0,
                    "avg_points": 20.0,
                },
                {
                    "name": "Anthony Edwards",
                    "team": "MIN",
                    "position": "PG/SG",
                    "appearances": 1,
                    "exposure_pct": 20.0,
                    "avg_points": 35.0,
                },
            ]
        )
    )
    snapshot = build_topn_structure_snapshot(
        _analysis(
            exposures=[
                {
                    "name": "Wendell Carter Jr",
                    "team": "ORL",
                    "position": "C",
                    "appearances": 2,
                    "exposure_pct": 40.0,
                    "avg_points": 30.0,
                },
                {
                    "name": "Darius Queen",
                    "team": "NOP",
                    "position": "PF",
                    "appearances": 5,
                    "exposure_pct": 100.0,
                    "avg_points": 20.0,
                },
                {
                    "name": "Anthony Edwards",
                    "team": "MIN",
                    "position": "PG/SG",
                    "appearances": 4,
                    "exposure_pct": 80.0,
                    "avg_points": 35.0,
                },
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
