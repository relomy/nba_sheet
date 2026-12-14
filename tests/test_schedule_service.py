import json
import logging
import os
from datetime import UTC, date, datetime

import requests
from nba_api.live.nba.library.http import NBALiveHTTP

import nba_sheet.services.implementations.schedule.nba_schedule_service as sched
from nba_sheet.services.lineup_notification_rendering import compact_tipoff
from nba_sheet.services.lineup_pipeline import _finalize_lineup_for_output
from tests.clock_lock import FIXED_NOW


def test_live_schedule_renders_tipoff_when_cdn_requires_referer(tmp_path, monkeypatch):
    def get_response(url, *, headers, **kwargs):
        response = requests.Response()
        response.url = url
        if headers.get("Referer") == "https://www.nba.com/":
            response.status_code = 200
            response._content = json.dumps(
                {
                    "scoreboard": {
                        "gameDate": "2026-10-21",
                        "games": [
                            {
                                "gameTimeUTC": "2026-10-22T02:00:00Z",
                                "homeTeam": {"teamTricode": "LAL"},
                                "awayTeam": {"teamTricode": "GSW"},
                            }
                        ],
                    }
                }
            ).encode()
        else:
            response.status_code = 403
            response._content = b"<html><h1>Access Denied</h1></html>"
        return response

    session = requests.Session()
    monkeypatch.setattr(session, "get", get_response)
    monkeypatch.setattr(NBALiveHTTP, "_session", session)
    tipoffs, matchups = sched.get_team_schedule(
        date(2026, 10, 21),
        cache_paths_for=lambda _: sched._CachePaths(root=tmp_path, file=tmp_path / "schedule.json"),
        stats_fetch=lambda *_: ({}, {}),
        now=datetime(2026, 10, 21, 18, tzinfo=UTC),
    )
    result = _finalize_lineup_for_output(
        "ETR DK Points",
        {
            "Lineup": [{"Name": "Draymond Green", "Team": "GSW", "Position": "C", "Salary": 4500, "DK Points": 24.6}],
            "Total DK Points": 24.6,
        },
        "DK Points",
        {},
        tipoffs,
        matchups,
        logging.getLogger(__name__),
    )

    assert result is not None
    assert result["Lineup"][0]["Tipoff (ET)"] == "2026-10-21 22:00"
    assert compact_tipoff(result["Lineup"][0]["Tipoff (ET)"]) == "1000"


def test_get_team_schedule_cache_hit_uses_cache(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 2)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    tipoffs_iso = {"LAL": "2026-01-03T00:30:00+00:00"}
    matchups = {"LAL": "LAL@BOS"}
    cache_file.write_text(
        json.dumps({"tipoffs": tipoffs_iso, "matchups": matchups}),
        encoding="utf-8",
    )
    os.utime(cache_file, (FIXED_NOW.timestamp(), FIXED_NOW.timestamp()))  # written at the synthetic now

    def fake_cache_paths_for(_slate_date):
        return sched._CachePaths(root=cache_dir, file=cache_file)

    def live_fetch(*_args, **_kwargs):
        raise AssertionError("live fetch should not run")

    def stats_fetch(*_args, **_kwargs):
        raise AssertionError("stats fetch should not run")

    tipoffs, got_matchups = sched.get_team_schedule(
        slate_date,
        cache_paths_for=fake_cache_paths_for,
        live_fetch=live_fetch,
        stats_fetch=stats_fetch,
        now=FIXED_NOW,
    )

    assert tipoffs["LAL"].isoformat() == "2026-01-03T00:30:00+00:00"
    assert got_matchups == matchups


def test_get_team_schedule_cache_miss_fetches_and_writes(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 3)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    def fake_cache_paths_for(_slate_date):
        return sched._CachePaths(root=cache_dir, file=cache_file)

    dt = datetime(2026, 1, 3, 0, 30, tzinfo=UTC)
    live_tipoffs = {"NYK": dt}
    live_matchups = {"NYK": "NYK@BOS"}

    def live_fetch(*_args, **_kwargs):
        return (live_tipoffs, live_matchups)

    def stats_fetch(*_args, **_kwargs):
        raise AssertionError("stats fallback should not run")

    tipoffs, matchups = sched.get_team_schedule(
        slate_date,
        cache_paths_for=fake_cache_paths_for,
        live_fetch=live_fetch,
        stats_fetch=stats_fetch,
        now=FIXED_NOW,
    )

    assert tipoffs["NYK"] == dt
    assert matchups == live_matchups
    assert cache_file.exists()

    cached = json.loads(cache_file.read_text(encoding="utf-8"))
    assert cached["tipoffs"]["NYK"] == dt.isoformat()
    assert cached["matchups"] == live_matchups


def test_get_team_schedule_falls_back_to_stats_when_live_empty(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 4)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    def fake_cache_paths_for(_slate_date):
        return sched._CachePaths(root=cache_dir, file=cache_file)

    def live_fetch(*_args, **_kwargs):
        return ({}, {})

    dt = datetime(2026, 1, 4, 1, 0, tzinfo=UTC)
    stats_tipoffs = {"CHI": dt}
    stats_matchups = {"CHI": "CHI@MIA"}

    def stats_fetch(*_args, **_kwargs):
        return (stats_tipoffs, stats_matchups)

    tipoffs, matchups = sched.get_team_schedule(
        slate_date,
        cache_paths_for=fake_cache_paths_for,
        live_fetch=live_fetch,
        stats_fetch=stats_fetch,
        now=FIXED_NOW,
    )

    assert tipoffs["CHI"] == dt
    assert matchups == stats_matchups


def test_get_team_schedule_normalizes_tipoff_to_utc_from_cache(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 5)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    tipoffs_iso = {"LAL": "2026-01-06T03:30:00+00:00"}
    matchups = {"LAL": "LAL@BOS"}
    cache_file.write_text(
        json.dumps({"tipoffs": tipoffs_iso, "matchups": matchups}),
        encoding="utf-8",
    )
    os.utime(cache_file, (FIXED_NOW.timestamp(), FIXED_NOW.timestamp()))  # written at the synthetic now

    def fake_cache_paths_for(_slate_date):
        return sched._CachePaths(root=cache_dir, file=cache_file)

    def live_fetch(*_args, **_kwargs):
        return ({}, {})

    def stats_fetch(*_args, **_kwargs):
        return ({}, {})

    tipoffs, got_matchups = sched.get_team_schedule(
        slate_date,
        cache_paths_for=fake_cache_paths_for,
        live_fetch=live_fetch,
        stats_fetch=stats_fetch,
        now=FIXED_NOW,
    )

    assert tipoffs["LAL"].tzinfo is not None
    assert tipoffs["LAL"].isoformat() == "2026-01-06T03:30:00+00:00"
    assert got_matchups == matchups


def test_live_and_stats_fetch_treat_index_error_as_fallback(monkeypatch):
    def boom(*_args, **_kwargs):
        raise IndexError("list index out of range")

    monkeypatch.setattr(sched.live_scoreboard, "ScoreBoard", boom)
    monkeypatch.setattr(sched, "_build_team_id_map", boom)
    today = FIXED_NOW.astimezone(sched.ET).date()

    assert sched._try_live_scoreboard_for(today, None, now=FIXED_NOW) == ({}, {})
    assert sched._try_stats_scoreboard_for(today, None) == ({}, {})
