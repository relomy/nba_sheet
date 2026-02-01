import json
from datetime import date, datetime, timezone
from pathlib import Path

import services.implementations.schedule.nba_schedule_service as sched


def test_get_team_schedule_cache_hit_uses_cache(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 2)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    tipoffs_iso = {"LAL": "2026-01-02T01:30:00+00:00"}
    matchups = {"LAL": "LAL@BOS"}
    cache_file.write_text(
        json.dumps({"tipoffs": tipoffs_iso, "matchups": matchups}),
        encoding="utf-8",
    )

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
    )

    assert tipoffs["LAL"].isoformat() == "2026-01-02T01:30:00+00:00"
    assert got_matchups == matchups


def test_get_team_schedule_cache_miss_fetches_and_writes(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 3)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    def fake_cache_paths_for(_slate_date):
        return sched._CachePaths(root=cache_dir, file=cache_file)
    dt = datetime(2026, 1, 3, 0, 30, tzinfo=timezone.utc)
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
    dt = datetime(2026, 1, 4, 1, 0, tzinfo=timezone.utc)
    stats_tipoffs = {"CHI": dt}
    stats_matchups = {"CHI": "CHI@MIA"}
    def stats_fetch(*_args, **_kwargs):
        return (stats_tipoffs, stats_matchups)

    tipoffs, matchups = sched.get_team_schedule(
        slate_date,
        cache_paths_for=fake_cache_paths_for,
        live_fetch=live_fetch,
        stats_fetch=stats_fetch,
    )

    assert tipoffs["CHI"] == dt
    assert matchups == stats_matchups


def test_get_team_schedule_normalizes_tipoff_to_utc_from_cache(tmp_path, monkeypatch):
    slate_date = date(2026, 1, 5)
    cache_dir = tmp_path / "schedule_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / f"{slate_date.isoformat()}.json"

    tipoffs_iso = {"LAL": "2026-01-05T03:30:00+00:00"}
    matchups = {"LAL": "LAL@BOS"}
    cache_file.write_text(
        json.dumps({"tipoffs": tipoffs_iso, "matchups": matchups}),
        encoding="utf-8",
    )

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
    )

    assert tipoffs["LAL"].tzinfo is not None
    assert tipoffs["LAL"].isoformat() == "2026-01-05T03:30:00+00:00"
    assert got_matchups == matchups
