from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs, build_browser_snapshot
from nba_sheet.services.projections.provider_normalizer import normalize_projection_table
from nba_sheet.services.types import ProjectionTable
from tests.browser_snapshot_helpers import CAPTURED_AT, ETR_UPDATED_AT, SMALL_POOL, TIPOFFS, etr_opto, etr_table


def _skip_reasons(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("BROWSER_SNAPSHOT_SKIPPED")]


def test_skips_without_etr_opto(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(etr_table(), None, ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=no_etr_opto"]


def test_skips_when_pool_has_fewer_than_eight_salaried_players(caplog: pytest.LogCaptureFixture) -> None:
    # Seven salaried players plus the zero-salary Ike Bench, who is not a pool player.
    rows = SMALL_POOL[:7] + SMALL_POOL[8:]

    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(rows), etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT)
    )

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=pool_too_small players=7"]


def test_none_salary_row_is_not_a_pool_player(caplog: pytest.LogCaptureFixture) -> None:
    # A record whose DK Salary is None (as a FLabs record carries before enrichment) is unsalaried.
    table = etr_table(SMALL_POOL[:7] + SMALL_POOL[8:])
    table["Ike Bench"] = {"Name": "Ike Bench", "Team": "DAL", "DK Position": "PG", "DK Salary": None}

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=pool_too_small players=7"]


def test_skips_when_two_players_derive_the_same_id(caplog: pytest.LogCaptureFixture) -> None:
    rows = SMALL_POOL + [
        ("P.J. Tucker", "DAL", "PF", "PF", "3000", 10.0, 15.0, None),
        ("PJ Tucker", "DAL", "PF", "PF", "3100", 11.0, 16.0, None),
    ]

    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(rows), etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT)
    )

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=duplicate_player_id id=pj-tucker-dal"]


def test_uses_numeric_etr_player_ids_and_falls_back_for_other_rows() -> None:
    table = etr_table()
    table["Ava Point"]["slateId"] = "12345678"
    table["Ben Shooter"]["slateId"] = "not-numeric"

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))

    assert snapshot is not None
    assert snapshot["idScheme"] == "source"
    assert snapshot["players"][0]["id"] == "12345678"
    assert snapshot["players"][1]["id"] == "ben-shooter-bos"
    assert snapshot["recommendation"]["picks"][0]["playerId"] == "12345678"


def test_skips_when_source_player_ids_collide(caplog: pytest.LogCaptureFixture) -> None:
    table = etr_table()
    table["Ava Point"]["slateId"] = "12345678"
    table["Ben Shooter"]["slateId"] = "12345678"

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=duplicate_source_player_id id=12345678"]


@pytest.mark.parametrize("site", ["", "FD"])
def test_numeric_etr_player_id_on_a_non_dk_row_falls_back_to_derived_id(site: str) -> None:
    table = etr_table()
    table["Ava Point"]["site"] = site
    table["Ava Point"]["slateId"] = "12345678"

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))

    assert snapshot is not None
    assert snapshot["idScheme"] == "derived"
    assert snapshot["players"][0]["id"] == "ava-point-atl"
    assert snapshot["recommendation"]["picks"][0]["playerId"] == "ava-point-atl"


def _set_slot(name: str, slot: str):
    def change(table, opto):
        next(entry for entry in opto["Lineup"] if entry["Name"] == name)["Position"] = slot

    return change


def _set_table(name: str, field: str, value):
    def change(table, opto):
        table[name][field] = value

    return change


def _rename_pick(name: str, new_name: str):
    def change(table, opto):
        next(entry for entry in opto["Lineup"] if entry["Name"] == name)["Name"] = new_name

    return change


def _drop_pick(table, opto):
    opto["Lineup"].pop()


def _bump_points(table, opto):
    opto["Total ETR DK Points"] += 1.0


def _bump_salary(table, opto):
    opto["Total Salary"] += 100


@pytest.mark.parametrize(
    ("change", "check"),
    [
        (_drop_pick, "pick_count"),
        (_set_slot("Finn Guard", "PG"), "duplicate_slot"),
        (_set_slot("Ben Shooter", "BENCH"), "unknown_slot"),
        (_rename_pick("Ben Shooter", "Finn Guard"), "duplicate_player"),
        (_set_table("Hal Util", "DK Salary", "0"), "unknown_player"),
        (_set_table("Ava Point", "YPosition", "C"), "slot_ineligible"),
        (_set_table("Hal Util", "DK Points", 0.0), "nonpositive_projection"),
        (_bump_points, "points_total"),
        (_bump_salary, "salary_total"),
        (_set_table("Ike Bench", "YPosition", "G"), "player_invalid"),
    ],
)
def test_skips_when_snapshot_fails_browser_invariants(change, check, caplog: pytest.LogCaptureFixture) -> None:
    table, opto = etr_table(), etr_opto()
    table["Ike Bench"]["DK Salary"] = "3000"  # A ninth pool player, so dropping one from the Opto keeps eight.
    change(table, opto)

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, opto, ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))

    assert snapshot is None
    assert _skip_reasons(caplog) == [f"BROWSER_SNAPSHOT_SKIPPED reason=self_check_failed check={check}"]


def test_skips_when_recommendation_exceeds_the_cap(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT), salary_cap=47000
    )

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=self_check_failed check=salary_cap"]


def test_timestamps_are_written_in_utc() -> None:
    eastern = ZoneInfo("America/New_York")
    updated_at = datetime(2026, 12, 4, 14, 5, tzinfo=eastern)
    captured_at = datetime(2026, 12, 4, 14, 7, 30, 123456, tzinfo=eastern)
    tipoffs = {team: tip.astimezone(eastern) for team, tip in TIPOFFS.items()}

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(etr_table(), etr_opto(), updated_at, tipoffs, captured_at))

    assert snapshot is not None
    assert snapshot["source"]["updatedAt"] == "2026-12-04T19:05:00Z"
    assert snapshot["capturedAt"] == "2026-12-04T19:07:30Z"
    assert snapshot["slate"]["date"] == "2026-12-04T23:00:00Z"


def test_rejects_a_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        build_browser_snapshot(
            BrowserSnapshotInputs(etr_table(), etr_opto(), datetime(2026, 12, 4, 19, 5), TIPOFFS, CAPTURED_AT)
        )


def test_skips_without_tipoffs(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = build_browser_snapshot(BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, {}, CAPTURED_AT))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=no_tipoffs"]


def _player(pid, name, team, positions, salary, projection, minutes):
    return {
        "id": pid,
        "name": name,
        "team": team,
        "positions": positions,
        "salary": salary,
        "projection": projection,
        "minutes": minutes,
        "tipoff": TIPOFFS[team].strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def test_builds_full_snapshot_from_etr_table_and_opto() -> None:
    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT)
    )

    assert snapshot == {
        "schemaVersion": 1,
        "snapshotId": "draftkings-classic-nba-main-2026-12-04",
        "idScheme": "derived",
        "slate": {
            "name": "NBA Main",
            "date": "2026-12-04T23:00:00Z",
            "site": "DraftKings",
            "contestType": "Classic",
            "salaryCap": 50000,
        },
        "source": {"name": "ETR", "updatedAt": "2026-12-04T19:05:00Z"},
        "capturedAt": "2026-12-04T19:07:30Z",
        "metric": "ETR DK Points",
        "players": [
            _player("ava-point-atl", "Ava Point", "ATL", ["PG"], 9000, 45.0, 34.0),
            _player("ben-shooter-bos", "Ben Shooter", "BOS", ["SG"], 7000, 35.0, 32.0),
            _player("cal-wing-chi", "Cal Wing", "CHI", ["SF"], 6000, 30.0, 30.0),
            _player("dan-forward-dal", "Dan Forward", "DAL", ["PF", "C"], 5000, 25.0, 28.0),
            _player("elie-centre-den", "Élie Centré", "DEN", ["C"], 6000, 28.0, 29.0),
            _player("finn-guard-atl", "Finn Guard", "ATL", ["PG", "SG"], 5500, 26.0, 27.0),
            _player("gus-flex-bos", "Gus Flex", "BOS", ["SF", "PF"], 5500, 24.5, 26.0),
            _player("hal-util-chi", "Hal Util", "CHI", ["C"], 4000, 20.0, 0.0),
        ],
        "recommendation": {
            "picks": [
                {"playerId": "ava-point-atl", "slot": "PG"},
                {"playerId": "ben-shooter-bos", "slot": "SG"},
                {"playerId": "cal-wing-chi", "slot": "SF"},
                {"playerId": "dan-forward-dal", "slot": "PF"},
                {"playerId": "elie-centre-den", "slot": "C"},
                {"playerId": "finn-guard-atl", "slot": "G"},
                {"playerId": "gus-flex-bos", "slot": "F"},
                {"playerId": "hal-util-chi", "slot": "UTIL"},
            ],
            "points": 233.5,
            "salary": 48000,
        },
    }


def _players_by_name(own_by_name: dict[str, float | str | None]) -> dict[str, dict]:
    table = etr_table()
    for name, own in own_by_name.items():
        table[name] = {**table[name], "DK Own": own}
    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT))
    assert snapshot is not None
    return {player["name"]: player for player in snapshot["players"]}


def test_ownership_is_kept_including_zero_and_omitted_when_missing_or_invalid() -> None:
    players = _players_by_name(
        {"Ava Point": 57.8, "Ben Shooter": 0.0, "Cal Wing": "12.5", "Dan Forward": "n/a", "Élie Centré": 140.0}
    )

    assert players["Ava Point"]["ownership"] == 57.8
    assert players["Ben Shooter"]["ownership"] == 0.0
    assert players["Cal Wing"]["ownership"] == 12.5
    assert "ownership" not in players["Dan Forward"]
    assert "ownership" not in players["Élie Centré"]
    assert "ownership" not in players["Finn Guard"]


def test_missing_ownership_survives_the_normalizer_as_missing_not_zero() -> None:
    base = etr_table()
    records: ProjectionTable = {
        "Ava Point": {**base["Ava Point"], "DK Own": None},
        "Ben Shooter": {**base["Ben Shooter"], "DK Own": 0},
        "Cal Wing": {**base["Cal Wing"], "DK Own": "22.5"},
    }
    table = normalize_projection_table(records)
    table = normalize_projection_table(table)  # a cached table is normalized again
    rest = {k: v for k, v in etr_table().items() if k not in table}
    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs({**rest, **table}, etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT)
    )

    assert snapshot is not None
    players = {p["name"]: p for p in snapshot["players"]}
    assert "ownership" not in players["Ava Point"]
    assert players["Ben Shooter"]["ownership"] == 0.0
    assert players["Cal Wing"]["ownership"] == 22.5


def _topn(found_count: int, appearances: dict[str, int]) -> dict:
    exposures = [
        {"name": name, "team": "", "position": "", "appearances": n, "exposure_pct": 0.0, "avg_points": 0.0}
        for name, n in appearances.items()
    ]
    return {
        "requested_count": 5,
        "found_count": found_count,
        "min_lineup_diff": 2,
        "must_have_min_appearances": 3,
        "core_locks": [],
        "must_haves": [],
        "strong_pool": [],
        "exposures": exposures,
        "ranked_lineups": [],
        "warning": None,
    }


def _build_with_topn(topn) -> dict | None:
    return build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, TIPOFFS, CAPTURED_AT, topn_analysis=topn)
    )


def test_top_lineups_carry_the_found_count_and_appearances_by_player_id() -> None:
    snapshot = _build_with_topn(_topn(4, {"Ava Point": 4, "Ben Shooter": 2, "Nobody Known": 1}))

    assert snapshot is not None
    assert snapshot["topLineups"] == {"count": 4, "appearances": {"ava-point-atl": 4, "ben-shooter-bos": 2}}


def _top_lineups_logs(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("BROWSER_SNAPSHOT_TOP_LINEUPS")]


def test_no_top_lineups_without_analysis_or_found_lineups(caplog: pytest.LogCaptureFixture) -> None:
    for topn in (None, _topn(0, {})):
        snapshot = _build_with_topn(topn)
        assert snapshot is not None
        assert "topLineups" not in snapshot
    assert _top_lineups_logs(caplog) == []


def test_malformed_analysis_never_stops_the_snapshot(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = _build_with_topn({"found_count": "five", "exposures": [{"name": "Ava Point"}]})

    assert snapshot is not None
    assert "topLineups" not in snapshot
    assert _top_lineups_logs(caplog) == ["BROWSER_SNAPSHOT_TOP_LINEUPS_SKIPPED reason=invalid_analysis"]


def test_appearances_above_the_found_count_are_dropped_not_published(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = _build_with_topn(_topn(3, {"Ava Point": 4}))

    assert snapshot is not None
    assert "topLineups" not in snapshot
    assert _top_lineups_logs(caplog) == ["BROWSER_SNAPSHOT_TOP_LINEUPS_SKIPPED reason=invalid_analysis"]


def test_players_carry_their_teams_tipoff_in_utc_and_none_when_unknown() -> None:
    tipoffs = {team: tip for team, tip in TIPOFFS.items() if team != "DEN"}

    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, tipoffs, CAPTURED_AT)
    )

    assert snapshot is not None
    tips = {player["name"]: player.get("tipoff") for player in snapshot["players"]}
    assert tips["Ava Point"] == "2026-12-04T23:00:00Z"
    assert tips["Ben Shooter"] == "2026-12-05T00:00:00Z"
    assert tips["Élie Centré"] is None
    assert "tipoff" not in next(p for p in snapshot["players"] if p["name"] == "Élie Centré")
