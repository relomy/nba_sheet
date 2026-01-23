from datetime import datetime, timezone

from services.late_swap import _slots_multiset, rebalance_for_late_swap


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
        "AAA": datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc),
        "BBB": datetime(2026, 1, 1, 20, 0, tzinfo=timezone.utc),
    }
    result = rebalance_for_late_swap(lineup, team_tipoffs)
    positions = {p["Name"]: p["Position"] for p in result}
    assert positions["Early PG"] == "PG"
    assert positions["Late Any"] == "UTIL"


def test_rebalance_for_late_swap_returns_original_on_ineligible() -> None:
    lineup = [
        {"Name": "Player A", "Team": "AAA", "Position": "PG", "Eligible": ""},
    ]
    team_tipoffs = {"AAA": datetime(2026, 1, 1, 18, 0, tzinfo=timezone.utc)}
    result = rebalance_for_late_swap(lineup, team_tipoffs)
    assert result == lineup
