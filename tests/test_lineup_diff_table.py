"""The lineup diff table: one ```diff block listing each player once, with Swaps and moves marked."""

from __future__ import annotations

import pytest

from nba_sheet.services.lineup_change_notifications import generate_compact_change_notifications
from nba_sheet.services.lineup_diff_table import build_lineup_diff_table
from nba_sheet.services.opto_comparison import OptoComparison, compare_optos
from nba_sheet.services.types import LineupEntry
from tests.clock_lock import FIXED_NOW
from tests.lineup_notification_helpers import assert_code_block_lines_fit_budget, lineup_entry, opto
from tests.typed_fixtures import lineup_change

ETR = "ETR DK Points"


def _player(position: str, name: str, team: str, salary: int, points: float, tip: str | None = None) -> LineupEntry:
    entry = lineup_entry(ETR, name, position, points, team=team, salary=salary)
    if tip is not None:
        entry["Tipoff (ET)"] = tip
    return entry


GARLAND = ("Darius Garland", "LAC", 7000, 40.2)
ELLIS = ("Keon Ellis", "BKN", 3200, 18.1)
LEONARD = ("Kawhi Leonard", "TOR", 7400, 42.4)
ADEBAYO = ("Bam Adebayo", "MIA", 10000, 54.6)
WAGNER = ("Moritz Wagner", "BKN", 3300, 18.9)
DUNN = ("Kris Dunn", "LAC", 3700, 22.7)
DAVIS = ("Anthony Davis", "WAS", 7600, 43.4)
YOUNG = ("Trae Young", "WAS", 7800, 41.7)
SCHRODER = ("Dennis Schroder", "CHA", 3700, 22.2)
BARRETT = ("RJ Barrett", "TOR", 6100, 33.5)
GREEN = ("Draymond Green", "GSW", 4500, 24.0)
JEROME = ("Ty Jerome", "MEM", 5200, 30.1)
SIAKAM = ("Pascal Siakam", "TOR", 6800, 35.0)
JACKSON = ("Jaren Jackson Jr.", "MEM", 7900, 44.1)
OUBRE = ("Kelly Oubre Jr.", "IND", 4800, 26.3)
DIABATE = ("Moussa Diabate", "CHA", 3500, 21.0)

OLD_SLOTS = [
    ("PG", GARLAND),
    ("SG", ELLIS),
    ("SF", LEONARD),
    ("PF", ADEBAYO),
    ("C", WAGNER),
    ("G", DUNN),
    ("F", DAVIS),
    ("UTIL", YOUNG),
]


def _lineup(slots: list[tuple[str, tuple[str, str, int, float]]]) -> list[LineupEntry]:
    return [_player(position, *player) for position, player in slots]


def _render(old: list[LineupEntry], new: list[LineupEntry]) -> str:
    old_names = {entry["Name"] for entry in old}
    new_names = {entry["Name"] for entry in new}
    change = {
        "metric": ETR,
        "added": [entry for entry in new if entry["Name"] not in old_names],
        "removed": [entry for entry in old if entry["Name"] not in new_names],
        "new_lineup": new,
        "old_lineup": old,
    }
    message = generate_compact_change_notifications([lineup_change(change)], now=FIXED_NOW)[0]
    assert_code_block_lines_fit_budget(message)
    return message


def test_one_player_swap_shows_the_removed_player_under_the_slot_they_left() -> None:
    new_slots = list(OLD_SLOTS)
    new_slots[1] = ("SG", BARRETT)

    message = _render(_lineup(OLD_SLOTS), _lineup(new_slots))

    assert message == (
        "🚨 **ETR Opto** · 1 swap ↗ 297.4 (+15.4)\n"
        "-# Why: re-optimized (no projection moves among swaps) · ETR n/a · FL n/a\n"
        "```diff\n"
        "  POS PLAYER   TM   SAL  PTS\n"
        "  PG  Garland  LAC  7.0 40.2\n"
        "+ SG  Barrett  TOR  6.1 33.5\n"
        "  SF  Leonard  TOR  7.4 42.4\n"
        "  PF  Adebayo  MIA 10.0 54.6\n"
        "  C   Wagner   BKN  3.3 18.9\n"
        "  G   Dunn     LAC  3.7 22.7\n"
        "  F   Davis    WAS  7.6 43.4\n"
        "  UT  Young    WAS  7.8 41.7\n"
        "\n"
        "- SG  Ellis    BKN  3.2 18.1\n"
        "```"
        "\n───\n```diff\n+ IN  Barrett\n- OUT Ellis\n```"
    )


def test_multiple_swaps_with_moves_mark_moved_players_with_their_old_slot() -> None:
    new_slots = [
        ("PG", SCHRODER),
        ("SG", BARRETT),
        ("SF", LEONARD),
        ("PF", ADEBAYO),
        ("C", GREEN),
        ("G", GARLAND),
        ("F", DAVIS),
        ("UTIL", DUNN),
    ]

    message = _render(_lineup(OLD_SLOTS), _lineup(new_slots))

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER    TM   SAL  PTS\n"
        "+ PG  Schroder  CHA  3.7 22.2\n"
        "+ SG  Barrett   TOR  6.1 33.5\n"
        "  SF  Leonard   TOR  7.4 42.4\n"
        "  PF  Adebayo   MIA 10.0 54.6\n"
        "+ C   Green     GSW  4.5 24.0\n"
        "  G   Garland   LAC  7.0 40.2 ↻PG\n"
        "  F   Davis     WAS  7.6 43.4\n"
        "  UT  Dunn      LAC  3.7 22.7 ↻G\n"
        "\n"
        "- SG  Ellis     BKN  3.2 18.1\n"
        "- C   Wagner    BKN  3.3 18.9\n"
        "- UT  Young     WAS  7.8 41.7\n"
        "```"
    )


def test_rebuild_collapses_removed_players_into_out_lines() -> None:
    new_slots = [
        ("PG", SCHRODER),
        ("SG", BARRETT),
        ("SF", LEONARD),
        ("PF", ADEBAYO),
        ("C", GREEN),
        ("G", DUNN),
        ("F", JEROME),
        ("UTIL", YOUNG),
    ]

    message = _render(_lineup(OLD_SLOTS), _lineup(new_slots))

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER    TM   SAL  PTS\n"
        "+ PG  Schroder  CHA  3.7 22.2\n"
        "+ SG  Barrett   TOR  6.1 33.5\n"
        "  SF  Leonard   TOR  7.4 42.4\n"
        "  PF  Adebayo   MIA 10.0 54.6\n"
        "+ C   Green     GSW  4.5 24.0\n"
        "  G   Dunn      LAC  3.7 22.7\n"
        "+ F   Jerome    MEM  5.2 30.1\n"
        "  UT  Young     WAS  7.8 41.7\n"
        "\n"
        "- out Garland·Ellis·Wagner·Davis\n"
        "```"
    )


def test_full_rebuild_wraps_out_lines_at_36_characters() -> None:
    new_slots = [
        ("PG", SCHRODER),
        ("SG", BARRETT),
        ("SF", SIAKAM),
        ("PF", JACKSON),
        ("C", GREEN),
        ("G", JEROME),
        ("F", OUBRE),
        ("UTIL", DIABATE),
    ]

    message = _render(_lineup(OLD_SLOTS), _lineup(new_slots))

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER    TM  SAL  PTS\n"
        "+ PG  Schroder  CHA 3.7 22.2\n"
        "+ SG  Barrett   TOR 6.1 33.5\n"
        "+ SF  Siakam    TOR 6.8 35.0\n"
        "+ PF  Jackson   MEM 7.9 44.1\n"
        "+ C   Green     GSW 4.5 24.0\n"
        "+ G   Jerome    MEM 5.2 30.1\n"
        "+ F   Oubre     IND 4.8 26.3\n"
        "+ UT  Diabate   CHA 3.5 21.0\n"
        "\n"
        "- out Garland·Ellis·Leonard·Adebayo\n"
        "- out Wagner·Dunn·Davis·Young\n"
        "```"
    )


def test_tip_column_shows_when_tip_data_is_present() -> None:
    old = [_player("PG", *GARLAND, tip="2026-02-08 19:30"), _player("SG", *ELLIS, tip="2026-02-08 22:30")]
    new = [_player("PG", *GARLAND, tip="2026-02-08 19:30"), _player("SG", *BARRETT)]

    message = _render(old, new)

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER   TM  TIP  SAL  PTS\n"
        "  PG  Garland  LAC 730  7.0 40.2\n+ SG  Barrett  TOR ?    6.1 33.5\n\n- SG  Ellis    BKN 1030 3.2 18.1\n```"
    )


def _comparison(old: list[LineupEntry], new: list[LineupEntry]) -> OptoComparison:
    """The new Opto against the old one; an empty ``old`` is no baseline Opto."""
    return compare_optos(ETR, opto(ETR, old) if old else None, opto(ETR, new))


def test_empty_table_has_no_header() -> None:
    assert build_lineup_diff_table(ETR, _comparison([], []), {}) == []


def test_long_names_are_cut_to_keep_rows_within_the_line_width_budget() -> None:
    old = [
        _player("PG", "Giannis Antetokounmpo", "MIL", 10000, 104.6, tip="2026-02-08 22:30"),
        _player("SG", *ELLIS),
    ]
    new = [
        _player("SF", "Giannis Antetokounmpo", "MIL", 10000, 104.6, tip="2026-02-08 22:30"),
        _player("SG", "Nickeil Alexander-Walker", "ATL", 5000, 25.0),
    ]

    message = _render(old, new)

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER   TM  TIP   SAL   PTS\n"
        "+ SG  Alexan…  ATL ?     5.0  25.0\n"
        "  SF  Anteto…  MIL 1030 10.0 104.6 ↻PG\n"
        "\n"
        "- SG  Ellis    BKN ?     3.2  18.1\n"
        "```"
    )


K_WILLIAMS = ("Kenrich Williams", "OKC", 3000, 20.0)
P_WILLIAMS = ("Patrick Williams", "CHI", 3100, 19.0)
JALEN_WILLIAMS = ("Jalen Williams", "OKC", 6000, 33.0)
JAYLIN_WILLIAMS = ("Jaylin Williams", "OKC", 3000, 17.0)


def _with_sg(player: tuple[str, str, int, float]) -> list[LineupEntry]:
    slots = list(OLD_SLOTS)
    slots[1] = ("SG", player)
    return _lineup(slots)


def test_players_sharing_a_last_name_get_first_initials() -> None:
    message = _render(_with_sg(P_WILLIAMS), _with_sg(K_WILLIAMS))

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER      TM   SAL  PTS\n"
        "  PG  Garland     LAC  7.0 40.2\n"
        "+ SG  K.Williams  OKC  3.0 20.0\n"
        "  SF  Leonard     TOR  7.4 42.4\n"
        "  PF  Adebayo     MIA 10.0 54.6\n"
        "  C   Wagner      BKN  3.3 18.9\n"
        "  G   Dunn        LAC  3.7 22.7\n"
        "  F   Davis       WAS  7.6 43.4\n"
        "  UT  Young       WAS  7.8 41.7\n"
        "\n"
        "- SG  P.Williams  CHI  3.1 19.0\n"
        "```"
    )


def test_players_sharing_a_last_name_and_initial_get_full_first_names() -> None:
    message = _render(_with_sg(JAYLIN_WILLIAMS), _with_sg(JALEN_WILLIAMS))

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER           TM   SAL  PTS\n"
        "  PG  Garland          LAC  7.0 40.2\n"
        "+ SG  Jalen Williams   OKC  6.0 33.0\n"
        "  SF  Leonard          TOR  7.4 42.4\n"
        "  PF  Adebayo          MIA 10.0 54.6\n"
        "  C   Wagner           BKN  3.3 18.9\n"
        "  G   Dunn             LAC  3.7 22.7\n"
        "  F   Davis            WAS  7.6 43.4\n"
        "  UT  Young            WAS  7.8 41.7\n"
        "\n"
        "- SG  Jaylin Williams  OKC  3.0 17.0\n"
        "```"
    )


def test_rebuild_out_lines_use_the_table_wide_disambiguated_names() -> None:
    new_slots = [
        ("PG", SCHRODER),
        ("SG", K_WILLIAMS),
        ("SF", BARRETT),
        ("PF", GREEN),
        ("C", JEROME),
        ("G", DUNN),
        ("F", DAVIS),
        ("UTIL", YOUNG),
    ]

    message = _render(_with_sg(P_WILLIAMS), _lineup(new_slots))

    assert message.split("```diff\n", 1)[1].split("\n───", 1)[0] == (
        "  POS PLAYER      TM  SAL  PTS\n"
        "+ PG  Schroder    CHA 3.7 22.2\n"
        "+ SG  K.Williams  OKC 3.0 20.0\n"
        "+ SF  Barrett     TOR 6.1 33.5\n"
        "+ PF  Green       GSW 4.5 24.0\n"
        "+ C   Jerome      MEM 5.2 30.1\n"
        "  G   Dunn        LAC 3.7 22.7\n"
        "  F   Davis       WAS 7.6 43.4\n"
        "  UT  Young       WAS 7.8 41.7\n"
        "\n"
        "- out Garland·P.Williams·Leonard\n"
        "- out Adebayo·Wagner\n"
        "```"
    )


def _swap_slots(count: int) -> list[tuple[str, tuple[str, str, int, float]]]:
    incoming = [("SG", BARRETT), ("C", GREEN), ("UTIL", SCHRODER), ("F", JEROME)]
    new_slots = list(OLD_SLOTS)
    for position, player in incoming[:count]:
        new_slots[[slot for slot, _ in OLD_SLOTS].index(position)] = (position, player)
    return new_slots


def test_removed_rows_are_ordered_by_old_slot_whatever_order_they_arrive_in() -> None:
    new = _lineup(_swap_slots(2))
    old = _lineup(OLD_SLOTS[::-1])  # Wagner (C) leaves before Ellis (SG) in the old Opto's order
    names = {entry["Name"]: entry["Name"].split()[-1] for entry in [*new, *old]}

    lines = build_lineup_diff_table(ETR, _comparison(old, new), names)

    assert lines[-3] == "" and lines[-2].startswith("- SG") and lines[-1].startswith("- C")


def _swap_table(count: int) -> list[str]:
    old = _lineup(OLD_SLOTS)
    new = _lineup(_swap_slots(count))
    names = {entry["Name"]: entry["Name"].split()[-1] for entry in [*new, *old]}
    return build_lineup_diff_table(ETR, _comparison(old, new), names)


@pytest.mark.parametrize(("count", "compact"), [(3, False), (4, True)])
def test_rebuild_threshold_switches_outgoing_rows_to_out_names(count: int, compact: bool) -> None:
    lines = _swap_table(count)

    after_blank = lines[lines.index("") + 1 :]
    assert all(line.startswith("- ") for line in after_blank)
    assert any(line.startswith("- out") for line in after_blank) is compact


def test_a_lineup_with_no_swaps_has_no_blank_line_or_outgoing_rows() -> None:
    lineup = _lineup(OLD_SLOTS)
    names = {entry["Name"]: entry["Name"].split()[-1] for entry in lineup}

    lines = build_lineup_diff_table(ETR, _comparison(lineup, lineup), names)

    assert "" not in lines
    assert not any(line.startswith("- ") for line in lines)


def test_a_first_lineup_with_everything_incoming_has_only_the_new_rows() -> None:
    lineup = _lineup(OLD_SLOTS)
    names = {entry["Name"]: entry["Name"].split()[-1] for entry in lineup}

    lines = build_lineup_diff_table(ETR, _comparison([], lineup), names)

    assert "" not in lines
    assert [line[:1] for line in lines[1:]] == ["+"] * len(lineup)
