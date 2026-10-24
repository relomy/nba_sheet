"""Worst-case messages, one per type: long names, tips, moves, clashing last names, long counts.

Each message is asserted exactly and against the mobile line-width budget, so a layout change that
overflows a phone screen fails here with the offending line.
"""

from __future__ import annotations

from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.topn_structure_notifications import (
    build_topn_structure_snapshot,
    diff_topn_structure_snapshots,
    render_topn_structure_message,
    render_topn_structure_notification,
)
from nba_sheet.services.types import PlayerDeltas
from tests.lineup_notification_helpers import (
    assert_code_block_lines_fit_budget,
    assert_components_fit_discord_limits,
    lineup_entry,
)
from tests.test_topn_structure_notifications import _analysis
from tests.typed_fixtures import lineup_change

METRIC = "ETR DK Points"


def _entry(name: str, position: str, team: str, salary: int, points: float, tip: str) -> dict[str, object]:
    return {**lineup_entry(METRIC, name, position, points, team=team, salary=salary), "Tipoff (ET)": tip}


def test_worst_case_lineup_message_fits_the_budget() -> None:
    sga = _entry("Shai Gilgeous-Alexander", "PG", "OKC", 10200, 55.5, "2026-02-08 19:30")
    jalen = _entry("Jalen Williams", "SG", "OKC", 6000, 33.0, "2026-02-08 22:30")
    jaylin = _entry("Jaylin Williams", "SF", "OKC", 3000, 17.0, "2026-02-08 22:30")
    giannis = _entry("Giannis Antetokounmpo", "PF", "MIL", 11000, 60.25, "2026-02-08 20:00")
    patrick = _entry("Patrick Williams", "SG", "CHI", 3100, 19.0, "2026-02-08 20:00")
    old_jalen = {**jalen, "Position": "PG"}
    change = {
        "metric": METRIC,
        "added": [sga],
        "removed": [patrick],
        "new_lineup": [sga, jalen, jaylin, giannis],
        "old_lineup": [old_jalen, patrick, jaylin, giannis],
        "same_as_etr": False,
        "player_deltas": {
            "Shai Gilgeous-Alexander": PlayerDeltas(points=4.1, minutes=4.0),
            "Patrick Williams": PlayerDeltas(points=-2.4),
            "Jalen Williams": PlayerDeltas(points=1.2),
        },
        "no_baseline": False,
    }

    [message] = generate_compact_change_notifications(
        [lineup_change(change)],
        required_players=["Jaylin Williams"],
        ignored_players=["Patrick Williams"],
    )

    assert_code_block_lines_fit_budget(message)
    assert message == (
        "🚨 **ETR Opto** · 1 swap · 1 move ↗ 165.8 (+36.5)\n"
        "-# ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER    TM  TIP   SAL  PTS\n"
        "+ PG  Gilgeou…  OKC 730  10.2 55.5\n"
        "  SG  Jalen W…  OKC 1030  6.0 33.0 ↻PG\n"
        "- SG  P.Willi…  CHI 800   3.1 19.0\n"
        "  SF  Jaylin …  OKC 1030  3.0 17.0\n"
        "  PF  Antetok…  MIL 800  11.0 60.2\n"
        "```\n"
        "───\n```diff\n+ IN  Gilgeous-Alexander\n+     Gilgeous-Alexander +4.1 (+4 min)\n- OUT P.Williams\n-     P.Williams −2.4\n\n↻ MOVE Jalen Williams PG → SG\n```\n"
        "Required players:\n"
        "```text\n"
        "Jaylin Williams  OKC\n"
        "```\n"
        "Ignored players:\n"
        "```text\n"
        "P.Williams\n"
        "```"
    )


def test_worst_case_top_n_message_fits_the_budget() -> None:
    def analysis(appearances: list[int]):
        names = ["Giannis Nwankwo-Onyekachukwu", "Jalen Williams", "Jaylin Williams", "Kenrich Williams"]
        return build_topn_structure_snapshot(
            _analysis(
                requested_count=20,
                found_count=20,
                must_have_min_appearances=15,
                exposures=[
                    {
                        "name": name,
                        "team": "MIL",
                        "position": "PF/C",
                        "appearances": count,
                        "exposure_pct": count * 5.0,
                        "avg_points": 50.0 - index,
                    }
                    for index, (name, count) in enumerate(zip(names, appearances, strict=True))
                ],
            )
        )

    previous = analysis([0, 8, 18, 2])
    current = analysis([12, 0, 20, 16])
    diff = diff_topn_structure_snapshots(previous, current, exposure_move_threshold=10.0)

    message = render_topn_structure_message(current, diff, previous_snapshot=previous)

    assert_code_block_lines_fit_budget(message)
    assert message == (
        "```diff\n"
        "Top-20 · 20/20 · min diff 2\n"
        "CORE Jaylin Williams ▲\n"
        "MUST K.Williams ▲\n"
        "POOL Nwankwo-Onyekachukwu\n"
        "+ K.Williams   MIL PF/C ■■■■□ 2→16/20\n"
        "+ Nwankwo-Ony… MIL PF/C ■■■□□ 0→12/20\n"
        "+ Jaylin Will… MIL PF/C ■■■■■ 18→20/20\n"
        "- Jalen Willi… MIL PF/C □□□□□ 8→0/20\n"
        "```"
    )

    movers_block = (
        "```diff\n"
        "+ K.Williams   MIL PF/C ■■■■□ 2→16/20\n"
        "+ Nwankwo-Ony… MIL PF/C ■■■□□ 0→12/20\n"
        "+ Jaylin Will… MIL PF/C ■■■■■ 18→20/20\n"
        "- Jalen Willi… MIL PF/C □□□□□ 8→0/20\n"
        "```"
    )
    card = render_topn_structure_notification(current, diff, previous_snapshot=previous).container
    assert card["components"][1]["content"] == movers_block
    assert_code_block_lines_fit_budget(movers_block)
    assert_components_fit_discord_limits([card])
