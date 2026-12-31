"""One readable copy per distinct ETR NBA update (made-up players only)."""

from __future__ import annotations

import gzip
import json
import os
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from nba_sheet.services.projection_history import save_projection_copy
from nba_sheet.services.run_results import RunResults
from tests.browser_snapshot_helpers import CAPTURED_AT, ETR_UPDATED_AT, TIPOFFS, etr_opto, etr_table

LATER = timedelta(minutes=30)


def results(**overrides: Any) -> RunResults:
    table = etr_table()
    table["Ava Point"].update({"slateId": "101", "DK Own": 57.8})
    table["Ben Shooter"].update({"slateId": "102", "DK Own": 0.0, "DK Own Missing": True})
    base = RunResults(table, etr_opto(), None, ETR_UPDATED_AT, False, dict(TIPOFFS), CAPTURED_AT)
    return replace(base, **overrides)


def changed_table():
    table = results().etr_table
    table["Hal Util"]["DK Points"] = 31.5
    return table


def save(directory: Path, run: RunResults) -> Path | None:
    return save_projection_copy(directory, run, required_players=["Ava Point"], ignored_players=["Ike Bench"])


def read(path: Path | None) -> dict[str, Any]:
    assert path is not None
    return json.loads(gzip.decompress(path.read_bytes()))


def test_copy_holds_the_slate_times_whole_pool_and_lineup(tmp_path: Path) -> None:
    path = save(tmp_path / "history", results())

    copy = read(path)
    assert path is not None and path.name.startswith("20261204T190500Z_")
    players = copy.pop("players")
    lineup = copy.pop("lineup")
    assert copy == {
        "version": 1,
        "slate": {"name": "NBA Main", "date": "2026-12-04", "firstTipoff": "2026-12-04T23:00:00Z"},
        "etrUpdatedAt": "2026-12-04T19:05:00Z",
        "fetchedAt": "2026-12-04T19:07:30Z",
        "requiredPlayers": ["Ava Point"],
        "ignoredPlayers": ["Ike Bench"],
    }
    assert len(players) == 8  # the ninth has no salary, so it is not in the pool
    assert players[0] == {
        "id": "101",
        "name": "Ava Point",
        "team": "ATL",
        "positions": ["PG"],
        "salary": 9000,
        "projection": 45.0,
        "minutes": 34.0,
        "ownership": 57.8,
        "tipoff": "2026-12-04T23:00:00Z",
    }
    assert "ownership" not in players[1]
    assert [pick["slot"] for pick in lineup["picks"]] == ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    assert lineup["picks"][0] == {"slot": "PG", "playerId": "101", "name": "Ava Point"}
    assert (lineup["points"], lineup["salary"]) == (233.5, 48000)


def test_unchanged_update_is_not_saved_twice_and_the_first_copy_stays(tmp_path: Path) -> None:
    first = save(tmp_path, results())
    assert first is not None
    before = first.read_bytes()
    reordered = dict(reversed(results().etr_table.items()))

    # A later rebuild of the same update: other constraints' lineup, another player order, a moved game.
    again = results(
        captured_at=CAPTURED_AT + LATER,
        etr_opto=None,
        etr_table=reordered,
        team_tipoffs={team: tip + LATER for team, tip in TIPOFFS.items()},
    )

    assert save(tmp_path, again) is None
    assert list(tmp_path.iterdir()) == [first]
    assert first.read_bytes() == before


@pytest.mark.parametrize(
    "change",
    [
        {"etr_updated_at": ETR_UPDATED_AT + LATER, "etr_table": changed_table()},
        {"etr_table": changed_table()},
        {"etr_updated_at": ETR_UPDATED_AT + LATER},
        # After the 23:00 UTC first game has started.
        {"etr_updated_at": TIPOFFS["ATL"] + LATER, "captured_at": TIPOFFS["ATL"] + LATER},
    ],
    ids=["new_time_and_projections", "new_projections_only", "new_time_only", "after_first_tipoff"],
)
def test_a_new_update_gets_its_own_copy(tmp_path: Path, change: dict[str, Any]) -> None:
    first = save(tmp_path, results())

    second = save(tmp_path, results(**change))

    assert second is not None
    assert set(tmp_path.iterdir()) == {first, second}


def test_update_without_a_real_etr_time_is_saved_once_by_content(tmp_path: Path) -> None:
    unknown = {"etr_updated_at_is_fallback": True}
    first = save(tmp_path, results(**unknown))

    copy = read(first)
    assert first is not None and first.name.startswith("unknown_")
    assert copy["etrUpdatedAt"] is None
    # Each run makes up a new time; only the content counts.
    assert save(tmp_path, results(**unknown, etr_updated_at=ETR_UPDATED_AT + LATER)) is None
    assert save(tmp_path, results(**unknown, etr_table=changed_table())) is not None


def test_unknown_time_with_content_already_saved_adds_nothing(tmp_path: Path) -> None:
    save(tmp_path, results())

    assert save(tmp_path, results(etr_updated_at_is_fallback=True)) is None


def test_missing_lineup_and_game_starts_are_null_not_an_error(tmp_path: Path) -> None:
    copy = read(save(tmp_path, results(etr_opto=None, team_tipoffs={})))

    assert copy["lineup"] is None
    assert copy["slate"] == {"name": "NBA Main", "date": None, "firstTipoff": None}
    assert "tipoff" not in copy["players"][0]


def test_empty_pool_saves_nothing(tmp_path: Path) -> None:
    assert save(tmp_path / "history", results(etr_table={})) is None
    assert not (tmp_path / "history").exists()


def test_a_failed_write_raises_and_leaves_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(_fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", explode)

    with pytest.raises(OSError, match="disk full"):
        save(tmp_path, results())

    assert list(tmp_path.iterdir()) == []
