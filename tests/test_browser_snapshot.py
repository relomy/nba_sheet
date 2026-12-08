from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from nba_sheet.services.browser_snapshot import BrowserSnapshotInputs, build_browser_snapshot
from tests.browser_snapshot_helpers import ETR_UPDATED_AT, SMALL_POOL, TIPOFFS, etr_opto, etr_table, fixed_clock


def _skip_reasons(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("BROWSER_SNAPSHOT_SKIPPED")]


def test_skips_without_etr_opto(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(etr_table(), None, ETR_UPDATED_AT, TIPOFFS, fixed_clock))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=no_etr_opto"]


def test_skips_when_pool_has_fewer_than_eight_salaried_players(caplog: pytest.LogCaptureFixture) -> None:
    # Seven salaried players plus the zero-salary Ike Bench, who is not a pool player.
    rows = SMALL_POOL[:7] + SMALL_POOL[8:]

    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(rows), etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock)
    )

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=pool_too_small players=7"]


def test_none_salary_row_is_not_a_pool_player(caplog: pytest.LogCaptureFixture) -> None:
    # A record whose DK Salary is None (as a FLabs record carries before enrichment) is unsalaried.
    table = etr_table(SMALL_POOL[:7] + SMALL_POOL[8:])
    table["Ike Bench"] = {"Name": "Ike Bench", "Team": "DAL", "DK Position": "PG", "DK Salary": None}

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=pool_too_small players=7"]


def test_skips_when_two_players_derive_the_same_id(caplog: pytest.LogCaptureFixture) -> None:
    rows = SMALL_POOL + [
        ("P.J. Tucker", "DAL", "PF", "PF", "3000", 10.0, 15.0, None),
        ("PJ Tucker", "DAL", "PF", "PF", "3100", 11.0, 16.0, None),
    ]

    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(rows), etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock)
    )

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=duplicate_player_id id=pj-tucker-dal"]


def test_uses_numeric_etr_player_ids_and_falls_back_for_other_rows() -> None:
    table = etr_table()
    table["Ava Point"]["slateId"] = "12345678"
    table["Ben Shooter"]["slateId"] = "not-numeric"

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock))

    assert snapshot is not None
    assert snapshot["idScheme"] == "source"
    assert snapshot["players"][0]["id"] == "12345678"
    assert snapshot["players"][1]["id"] == "ben-shooter-bos"
    assert snapshot["recommendation"]["picks"][0]["playerId"] == "12345678"


def test_skips_when_source_player_ids_collide(caplog: pytest.LogCaptureFixture) -> None:
    table = etr_table()
    table["Ava Point"]["slateId"] = "12345678"
    table["Ben Shooter"]["slateId"] = "12345678"

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock))

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=duplicate_source_player_id id=12345678"]


@pytest.mark.parametrize("site", ["", "FD"])
def test_numeric_etr_player_id_on_a_non_dk_row_falls_back_to_derived_id(site: str) -> None:
    table = etr_table()
    table["Ava Point"]["site"] = site
    table["Ava Point"]["slateId"] = "12345678"

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock))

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

    snapshot = build_browser_snapshot(BrowserSnapshotInputs(table, opto, ETR_UPDATED_AT, TIPOFFS, fixed_clock))

    assert snapshot is None
    assert _skip_reasons(caplog) == [f"BROWSER_SNAPSHOT_SKIPPED reason=self_check_failed check={check}"]


def test_skips_when_recommendation_exceeds_the_cap(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock), salary_cap=47000
    )

    assert snapshot is None
    assert _skip_reasons(caplog) == ["BROWSER_SNAPSHOT_SKIPPED reason=self_check_failed check=salary_cap"]


def test_timestamps_are_written_in_utc() -> None:
    eastern = ZoneInfo("America/New_York")
    updated_at = datetime(2026, 12, 4, 14, 5, tzinfo=eastern)
    captured_at = datetime(2026, 12, 4, 14, 7, 30, 123456, tzinfo=eastern)
    tipoffs = {team: tip.astimezone(eastern) for team, tip in TIPOFFS.items()}

    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), updated_at, tipoffs, lambda: captured_at)
    )

    assert snapshot is not None
    assert snapshot["source"]["updatedAt"] == "2026-12-04T19:05:00Z"
    assert snapshot["capturedAt"] == "2026-12-04T19:07:30Z"
    assert snapshot["slate"]["date"] == "2026-12-04T23:00:00Z"


def test_rejects_a_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        build_browser_snapshot(
            BrowserSnapshotInputs(etr_table(), etr_opto(), datetime(2026, 12, 4, 19, 5), TIPOFFS, fixed_clock)
        )


def test_skips_without_tipoffs(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = build_browser_snapshot(BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, {}, fixed_clock))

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
    }


def test_builds_full_snapshot_from_etr_table_and_opto() -> None:
    snapshot = build_browser_snapshot(
        BrowserSnapshotInputs(etr_table(), etr_opto(), ETR_UPDATED_AT, TIPOFFS, fixed_clock)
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
