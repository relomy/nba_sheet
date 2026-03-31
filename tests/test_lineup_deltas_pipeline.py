import datetime
from zoneinfo import ZoneInfo

from nba_sheet.services.lineup_handler import process_lineups
from nba_sheet.services.lineup_pipeline import _build_etr_topn_analysis, optimize_lineups
from nba_sheet.services.player_deltas_service import save_projection_data
from tests.typed_fixtures import minimal_setup_data


class _SheetStub:
    def get_ignored_players(self):
        return []

    def get_required_players(self):
        return []


def _make_player(name, pos, team, points, salary=5000):
    return {
        "Team": team,
        "DK Position": pos,
        "DK Salary": str(salary),
        "Minutes": 30.0,
        "DK Points": float(points),
    }


def _baseline_data():
    return {
        "PG1": _make_player("PG1", "PG", "AAA", 32),
        "SG1": _make_player("SG1", "SG", "BBB", 31),
        "SF1": _make_player("SF1", "SF", "CCC", 30),
        "PF1": _make_player("PF1", "PF", "DDD", 29),
        "C1": _make_player("C1", "C", "EEE", 28),
        "G1": _make_player("G1", "PG", "FFF", 27),
        "F1": _make_player("F1", "SF", "GGG", 26),
        "U1": _make_player("U1", "SF", "HHH", 25),
    }


def _top_n_data():
    return {
        "PG1": _make_player("PG1", "PG", "AAA", 50),
        "PG2": _make_player("PG2", "PG", "BBB", 49),
        "SG1": _make_player("SG1", "SG", "CCC", 48),
        "SG2": _make_player("SG2", "SG", "DDD", 47),
        "SF1": _make_player("SF1", "SF", "EEE", 46),
        "SF2": _make_player("SF2", "SF", "FFF", 45),
        "PF1": _make_player("PF1", "PF", "GGG", 44),
        "PF2": _make_player("PF2", "PF", "HHH", 43),
        "C1": _make_player("C1", "C", "III", 42),
        "C2": _make_player("C2", "C", "JJJ", 41),
        "G1": _make_player("G1", "PG/SG", "KKK", 40),
        "F1": _make_player("F1", "SF/PF", "LLL", 39),
        "U1": _make_player("U1", "PG/SG/SF/PF", "MMM", 38),
    }


def _averaged_data():
    data = _baseline_data()
    for index, player in enumerate(data.values(), start=1):
        player["Avg DK Points"] = float(100 - index)
    return data


def _tipoffs():
    base = datetime.datetime(2026, 1, 1, 0, 0, tzinfo=ZoneInfo("UTC"))
    return {
        tm: base
        for tm in [
            "AAA",
            "BBB",
            "CCC",
            "DDD",
            "EEE",
            "FFF",
            "GGG",
            "HHH",
            "III",
            "JJJ",
            "KKK",
            "LLL",
            "MMM",
        ]
    }


def _matchups():
    return {
        tm: f"{tm}@{tm}"
        for tm in [
            "AAA",
            "BBB",
            "CCC",
            "DDD",
            "EEE",
            "FFF",
            "GGG",
            "HHH",
            "III",
            "JJJ",
            "KKK",
            "LLL",
            "MMM",
        ]
    }


def test_optimize_and_process_lineups_adds_deltas(temp_metric_cache, temp_lineup_file):
    # Seed previous projection data to generate deltas
    previous = {name: {"DK Points": 20.0, "Minutes": 25.0} for name in _baseline_data().keys()}
    save_projection_data("DK Points", previous)

    setup_data = minimal_setup_data(sheet=_SheetStub())

    optimal, _ = optimize_lineups(
        data_dict=_baseline_data(),
        combined_dict={},
        flabs_dict={},
        etr_data_available=True,
        setup_data=setup_data,
        team_tipoffs=_tipoffs(),
        team_matchups=_matchups(),
    )

    changes = process_lineups(optimal)
    assert changes, "Expected lineup changes to be detected on first run"

    for lineup in optimal.values():
        for player in lineup.get("Lineup", []):
            assert player.get("delta_points"), "delta_points should be populated"
            assert player.get("delta_minutes"), "delta_minutes should be populated"


def test_optimize_lineups_uses_etr_top_n_rank_one_as_canonical_lineup():
    setup_data = minimal_setup_data(sheet=_SheetStub())
    setup_data["top_lineups_count"] = 3
    setup_data["min_lineup_diff"] = 2
    setup_data["must_have_min_appearances"] = 2

    optimal, etr_analysis = optimize_lineups(
        data_dict=_top_n_data(),
        combined_dict={},
        flabs_dict={},
        etr_data_available=True,
        setup_data=setup_data,
        team_tipoffs=_tipoffs(),
        team_matchups=_matchups(),
    )

    assert etr_analysis is not None
    assert optimal["ETR DK Points"] == etr_analysis["ranked_lineups"][0]
    assert optimal["ETR DK Points"] is not etr_analysis["ranked_lineups"][0]
    assert etr_analysis["requested_count"] == 3
    assert etr_analysis["found_count"] == 3
    assert len(etr_analysis["ranked_lineups"]) == 3
    assert etr_analysis["warning"] is None
    assert etr_analysis["exposures"]
    assert set(etr_analysis["core_locks"]).isdisjoint(set(etr_analysis["must_haves"]))
    assert set(etr_analysis["must_haves"]).isdisjoint(set(etr_analysis["strong_pool"]))
    assert set(etr_analysis["core_locks"]).isdisjoint(set(etr_analysis["strong_pool"]))
    first_exposure = etr_analysis["exposures"][0]
    assert first_exposure["team"]
    assert first_exposure["position"]

    canonical_lineup = optimal["ETR DK Points"]
    top_rank_lineup = etr_analysis["ranked_lineups"][0]
    canonical_lineup["Lineup"][0]["Name"] = "Canonical Mutation"
    assert top_rank_lineup["Lineup"][0]["Name"] != "Canonical Mutation"

    top_rank_lineup["Lineup"][0]["Name"] = "Analysis Mutation"
    assert canonical_lineup["Lineup"][0]["Name"] != "Analysis Mutation"


def test_optimize_lineups_uses_explicit_averaged_metric_block():
    setup_data = minimal_setup_data(sheet=_SheetStub())

    optimal, etr_analysis = optimize_lineups(
        data_dict=_baseline_data(),
        combined_dict=_averaged_data(),
        flabs_dict={},
        etr_data_available=False,
        setup_data=setup_data,
        team_tipoffs=_tipoffs(),
        team_matchups=_matchups(),
    )

    assert etr_analysis is None
    assert "Averaged DK Points" in optimal
    averaged_lineup = optimal["Averaged DK Points"]
    assert averaged_lineup["Lineup"]
    assert averaged_lineup["Total Averaged DK Points"] > 0


def test_build_etr_topn_analysis_uses_first_observed_display_position():
    ranked_lineups = [
        {
            "Lineup": [
                {
                    "Name": "Player A",
                    "Team": "AAA",
                    "Eligible": "PG/SG",
                    "Position": "UTIL",
                    "ETR DK Points": 10.0,
                }
            ],
            "Total Salary": 5000,
            "Total ETR DK Points": 10.0,
        },
        {
            "Lineup": [
                {
                    "Name": "Player A",
                    "Team": "AAA",
                    "Eligible": "PG/SG",
                    "Position": "PG",
                    "ETR DK Points": 9.0,
                }
            ],
            "Total Salary": 5000,
            "Total ETR DK Points": 9.0,
        },
    ]

    analysis = _build_etr_topn_analysis(
        ranked_lineups,
        requested_count=3,
        min_lineup_diff=2,
        must_have_min_appearances=2,
    )

    assert analysis["exposures"][0]["position"] == "PG/SG"
    assert analysis["exposures"][0]["appearances"] == 2
    assert analysis["warning"] == "Requested 3 ETR Top-N lineups but found 2."
