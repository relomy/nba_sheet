import logging
from datetime import UTC, datetime

import pytest

from nba_sheet.services.late_swap import LateSwapLogMode, _slots_multiset, rebalance_for_late_swap


def test_slots_multiset_orders_least_to_most_flexible() -> None:
    lineup = [
        {"Position": "UTIL"},
        {"Position": "PG"},
        {"Position": "G"},
        {"Position": "PF"},
    ]
    slots = _slots_multiset(lineup)
    assert slots == ["PF", "PG", "G", "UTIL"]


def test_rebalance_for_late_swap_prefers_earliest_for_least_flex() -> None:
    lineup = [
        {"Name": "Early PG", "Team": "AAA", "Position": "UTIL", "Eligible": "PG"},
        {"Name": "Late Any", "Team": "BBB", "Position": "PG", "Eligible": "PG/SG"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    }
    result = rebalance_for_late_swap(lineup, team_tipoffs)
    positions = {p["Name"]: p["Position"] for p in result}
    assert positions["Early PG"] == "PG"
    assert positions["Late Any"] == "UTIL"


@pytest.mark.parametrize("log_mode", [LateSwapLogMode.QUIET, "quiet"])
def test_rebalance_for_late_swap_quiet_mode_suppresses_position_change_logs(caplog, log_mode) -> None:
    lineup = [
        {"Name": "Early PG", "Team": "AAA", "Position": "UTIL", "Eligible": "PG"},
        {"Name": "Late Any", "Team": "BBB", "Position": "PG", "Eligible": "PG/SG"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    }
    caplog.set_level(logging.INFO)

    result = rebalance_for_late_swap(lineup, team_tipoffs, log_mode=log_mode)
    positions = {p["Name"]: p["Position"] for p in result}

    assert positions["Early PG"] == "PG"
    assert positions["Late Any"] == "UTIL"
    assert not any("Late-swap:" in record.message for record in caplog.records)


@pytest.mark.parametrize("log_mode", [LateSwapLogMode.DEFAULT, "default"])
def test_rebalance_for_late_swap_default_mode_keeps_logging_and_rebalances(caplog, log_mode) -> None:
    lineup = [
        {"Name": "Early PG", "Team": "AAA", "Position": "UTIL", "Eligible": "PG"},
        {"Name": "Late Any", "Team": "BBB", "Position": "PG", "Eligible": "PG/SG"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    }
    caplog.set_level(logging.INFO)

    result = rebalance_for_late_swap(lineup, team_tipoffs, log_mode=log_mode)
    positions = {p["Name"]: p["Position"] for p in result}

    assert positions["Early PG"] == "PG"
    assert positions["Late Any"] == "UTIL"
    assert any("Late-swap:" in record.message for record in caplog.records)


def test_rebalance_for_late_swap_rejects_invalid_log_mode() -> None:
    lineup = [
        {"Name": "Early PG", "Team": "AAA", "Position": "UTIL", "Eligible": "PG"},
        {"Name": "Late Any", "Team": "BBB", "Position": "PG", "Eligible": "PG/SG"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    }

    with pytest.raises(ValueError):
        rebalance_for_late_swap(lineup, team_tipoffs, log_mode="invalid")


def test_rebalance_for_late_swap_reads_an_empty_eligibility_as_the_current_slot() -> None:
    lineup = [
        {"Name": "Player A", "Team": "AAA", "Position": "PG", "Eligible": ""},
    ]
    team_tipoffs = {"AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC)}
    result = rebalance_for_late_swap(lineup, team_tipoffs)
    assert result == lineup


def test_rebalance_for_late_swap_empty_lineup() -> None:
    assert rebalance_for_late_swap([], {}) == []


def test_rebalance_for_late_swap_infeasible_slot_returns_original(caplog) -> None:
    lineup = [
        {"Name": "Player A", "Team": "AAA", "Position": "PG", "Eligible": "PG"},
        {"Name": "Player B", "Team": "BBB", "Position": "SG", "Eligible": "PG"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 19, 0, tzinfo=UTC),
    }
    with caplog.at_level(logging.WARNING):
        result = rebalance_for_late_swap(lineup, team_tipoffs)

    assert result is lineup
    assert [(r.name, r.levelname, r.getMessage()) for r in caplog.records] == [
        (
            "nba_sheet.services.late_swap",
            "WARNING",
            (
                "Late-swap could not seat the lineup; returning original lineup. "
                "Hint: ensure lineup rows include 'Eligible' or 'DK Position'/'YPosition'."
            ),
        )
    ]


def test_rebalance_for_late_swap_breaks_a_start_time_tie_so_g_keeps_a_late_starter() -> None:
    lineup = [
        {"Name": "A", "Team": "LATE", "Position": "UTIL", "Eligible": "PG"},
        {"Name": "B", "Team": "LATE", "Position": "C", "Eligible": "C"},
        {"Name": "E", "Team": "EARLY", "Position": "G", "Eligible": "PG/C"},
    ]
    team_tipoffs = {
        "EARLY": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "LATE": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    }

    result = rebalance_for_late_swap(lineup, team_tipoffs)

    assert {p["Name"]: p["Position"] for p in result} == {"A": "G", "B": "UTIL", "E": "C"}


def test_rebalance_for_late_swap_locks_tight_pg_slot() -> None:
    lineup = [
        {"Name": "Only PG", "Team": "AAA", "Position": "PG", "Eligible": "PG/SG"},
        {"Name": "SG Only", "Team": "BBB", "Position": "SG", "Eligible": "SG"},
        {"Name": "SF Only", "Team": "CCC", "Position": "SF", "Eligible": "SF"},
        {"Name": "PF Only", "Team": "DDD", "Position": "PF", "Eligible": "PF"},
        {"Name": "C Only", "Team": "EEE", "Position": "C", "Eligible": "C"},
        {"Name": "Flex F", "Team": "FFF", "Position": "F", "Eligible": "SF/PF"},
        {"Name": "Flex G", "Team": "GGG", "Position": "UTIL", "Eligible": "SG"},
        {"Name": "Util Any", "Team": "HHH", "Position": "UTIL", "Eligible": "PF"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 18, 30, tzinfo=UTC),
        "CCC": datetime(2026, 1, 1, 19, 0, tzinfo=UTC),
        "DDD": datetime(2026, 1, 1, 19, 30, tzinfo=UTC),
        "EEE": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
        "FFF": datetime(2026, 1, 1, 20, 30, tzinfo=UTC),
        "GGG": datetime(2026, 1, 1, 21, 0, tzinfo=UTC),
        "HHH": datetime(2026, 1, 1, 21, 30, tzinfo=UTC),
    }
    result = rebalance_for_late_swap(lineup, team_tipoffs)
    positions = {p["Name"]: p["Position"] for p in result}
    assert positions["Only PG"] == "PG"


def test_rebalance_for_late_swap_real_lineup_tight_pg() -> None:
    lineup = [
        {
            "Name": "Jalen Johnson",
            "Team": "ATL",
            "Position": "UTIL",
            "Eligible": "PF",
            "Tipoff (ET)": "2026-01-31 19:00",
        },
        {
            "Name": "Kelly Oubre Jr.",
            "Team": "PHI",
            "Position": "SG",
            "Eligible": "SG/SF",
            "Tipoff (ET)": "2026-01-31 19:30",
        },
        {
            "Name": "Joel Embiid",
            "Team": "PHI",
            "Position": "C",
            "Eligible": "C",
            "Tipoff (ET)": "2026-01-31 19:30",
        },
        {
            "Name": "Ayo Dosunmu",
            "Team": "CHI",
            "Position": "PG",
            "Eligible": "PG/SG",
            "Tipoff (ET)": "2026-01-31 20:00",
        },
        {
            "Name": "Kevin Huerter",
            "Team": "CHI",
            "Position": "G",
            "Eligible": "SG/SF",
            "Tipoff (ET)": "2026-01-31 20:00",
        },
        {
            "Name": "Matas Buzelis",
            "Team": "CHI",
            "Position": "F",
            "Eligible": "PF",
            "Tipoff (ET)": "2026-01-31 20:00",
        },
        {
            "Name": "Patrick Williams",
            "Team": "CHI",
            "Position": "PF",
            "Eligible": "PF/C",
            "Tipoff (ET)": "2026-01-31 20:00",
        },
        {
            "Name": "Jaime Jaquez Jr.",
            "Team": "MIA",
            "Position": "SF",
            "Eligible": "SF/PF",
            "Tipoff (ET)": "2026-01-31 20:00",
        },
    ]
    team_tipoffs = {
        "ATL": datetime(2026, 1, 31, 19, 0, tzinfo=UTC),
        "PHI": datetime(2026, 1, 31, 19, 30, tzinfo=UTC),
        "CHI": datetime(2026, 1, 31, 20, 0, tzinfo=UTC),
        "MIA": datetime(2026, 1, 31, 20, 0, tzinfo=UTC),
    }
    result = rebalance_for_late_swap(lineup, team_tipoffs)
    positions = {p["Name"]: p["Position"] for p in result}
    assert positions["Ayo Dosunmu"] == "PG"
    assert positions["Jalen Johnson"] == "PF"


def test_rebalance_for_late_swap_returns_original_lineup_on_unexpected_error(monkeypatch, caplog) -> None:
    from nba_sheet.services import late_swap

    def boom(*_args, **_kwargs):
        raise ZeroDivisionError("unexpected")

    monkeypatch.setattr(late_swap, "_slots_multiset", boom)
    lineup = [{"Name": "A", "Team": "AAA", "Position": "PG", "Eligible": "PG"}]

    with caplog.at_level(logging.ERROR):
        result = rebalance_for_late_swap(lineup, {})

    assert result is lineup
    assert [(r.name, r.levelname, r.getMessage()) for r in caplog.records] == [
        ("nba_sheet.services.late_swap", "ERROR", "Late-swap rebalancing failed; returning original lineup.")
    ]
    assert caplog.records[0].exc_info is not None
    assert caplog.records[0].exc_info[0] is ZeroDivisionError


def test_rebalance_for_late_swap_returns_swapped_lineup_when_change_logging_fails(monkeypatch, caplog) -> None:
    from nba_sheet.services import late_swap

    def boom(*_args, **_kwargs):
        raise ZeroDivisionError("log boom")

    monkeypatch.setattr(late_swap, "_log_late_swap_changes", boom)
    lineup = [
        {"Name": "Early PG", "Team": "AAA", "Position": "UTIL", "Eligible": "PG"},
        {"Name": "Late Any", "Team": "BBB", "Position": "PG", "Eligible": "PG/SG"},
    ]
    team_tipoffs = {
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=UTC),
        "BBB": datetime(2026, 1, 1, 20, 0, tzinfo=UTC),
    }

    with caplog.at_level(logging.WARNING):
        result = rebalance_for_late_swap(lineup, team_tipoffs)

    assert {p["Name"]: p["Position"] for p in result} == {"Early PG": "PG", "Late Any": "UTIL"}
    assert [(r.name, r.levelname, r.getMessage()) for r in caplog.records] == [
        ("nba_sheet.services.late_swap", "WARNING", "Late-swap change-log failed; returning swapped lineup.")
    ]
    assert caplog.records[0].exc_info is not None
