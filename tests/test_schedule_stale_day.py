"""Just after midnight the NBA live scoreboard still serves last night's games; they must not become today's slate."""

import json
from datetime import UTC, date, datetime

import requests
from nba_api.live.nba.library.http import NBALiveHTTP

import nba_sheet.services.implementations.schedule.nba_schedule_service as sched
from nba_sheet.services.slate_window import is_after_last_tip, resolve_slate_window

SUNDAY = date(2026, 12, 13)
JUST_AFTER_MIDNIGHT = datetime(2026, 12, 13, 5, 4, tzinfo=UTC)  # 00:04 ET on Sunday
SATURDAY_GAMES = {"MEM": "2026-12-12T22:00:00+00:00", "ATL": "2026-12-13T03:00:00+00:00"}
SATURDAY_MATCHUPS = {"MEM": "MIL@MEM", "ATL": "POR@ATL"}
SUNDAY_EARLY = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)  # 1:00 PM ET
SUNDAY_LATE = datetime(2026, 12, 14, 3, 30, tzinfo=UTC)  # 10:30 PM ET Sunday, Monday in UTC


def _write_cache(directory, day: date, tipoffs: dict[str, str], matchups: dict[str, str]):
    path = directory / f"{day.isoformat()}.json"
    path.write_text(json.dumps({"tipoffs": tipoffs, "matchups": matchups}), encoding="utf-8")
    return path


def _paths(path):
    return lambda _day: sched._CachePaths(root=path.parent, file=path)


def test_cache_holding_last_nights_games_reads_as_empty(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path))
    _write_cache(tmp_path, SUNDAY, SATURDAY_GAMES, SATURDAY_MATCHUPS)

    assert sched.read_cached_tipoffs(SUNDAY) == {}


def test_late_tip_is_kept_by_its_eastern_date(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path))
    _write_cache(tmp_path, SUNDAY, {"LAL": SUNDAY_LATE.isoformat(), **SATURDAY_GAMES}, {})

    assert sched.read_cached_tipoffs(SUNDAY) == {"LAL": SUNDAY_LATE}


def test_stale_cache_after_midnight_gives_todays_window_not_after_last_tip(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path))
    _write_cache(tmp_path, SUNDAY, SATURDAY_GAMES, SATURDAY_MATCHUPS)
    fetched: list[date] = []

    def fetch_schedule(day: date) -> dict[str, datetime]:
        fetched.append(day)
        return {"BOS": SUNDAY_EARLY, "LAL": SUNDAY_LATE}

    window = resolve_slate_window(JUST_AFTER_MIDNIGHT, sched.read_cached_tipoffs, fetch_schedule)

    assert fetched == [SUNDAY]
    assert window is not None
    assert (window.first_tip, window.last_tip) == (SUNDAY_EARLY, SUNDAY_LATE)
    assert not is_after_last_tip(window, JUST_AFTER_MIDNIGHT)


def test_fresh_wrong_day_cache_is_a_miss_and_is_rewritten(tmp_path) -> None:
    path = _write_cache(tmp_path, SUNDAY, SATURDAY_GAMES, SATURDAY_MATCHUPS)

    tipoffs, matchups = sched.get_team_schedule(
        SUNDAY,
        cache_paths_for=_paths(path),
        live_fetch=lambda *_: ({}, {}),
        stats_fetch=lambda *_: ({"BOS": SUNDAY_EARLY}, {"BOS": "NYK@BOS"}),
    )

    assert tipoffs == {"BOS": SUNDAY_EARLY}
    assert matchups == {"BOS": "NYK@BOS"}
    assert json.loads(path.read_text(encoding="utf-8"))["tipoffs"] == {"BOS": SUNDAY_EARLY.isoformat()}


def test_live_scoreboard_still_on_last_night_falls_through_to_stats(tmp_path, monkeypatch) -> None:
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return JUST_AFTER_MIDNIGHT.astimezone(tz)

    def get_response(url, **_kwargs):
        response = requests.Response()
        response.url = url
        response.status_code = 200
        games = [
            {
                "gameTimeUTC": "2026-12-13T03:00:00Z",
                "homeTeam": {"teamTricode": "ATL"},
                "awayTeam": {"teamTricode": "POR"},
            }
        ]
        response._content = json.dumps({"scoreboard": {"gameDate": "2026-12-12", "games": games}}).encode()
        return response

    session = requests.Session()
    monkeypatch.setattr(session, "get", get_response)
    monkeypatch.setattr(NBALiveHTTP, "_session", session)
    monkeypatch.setattr(sched, "datetime", FrozenDatetime)

    assert sched._try_live_scoreboard_for(SUNDAY, None) == ({}, {})
    tipoffs, _ = sched.get_team_schedule(
        SUNDAY,
        cache_paths_for=_paths(tmp_path / "schedule.json"),
        stats_fetch=lambda *_: ({"BOS": SUNDAY_EARLY}, {"BOS": "NYK@BOS"}),
    )
    assert tipoffs == {"BOS": SUNDAY_EARLY}


def test_live_games_from_another_eastern_day_are_dropped_from_todays_board(monkeypatch) -> None:
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return JUST_AFTER_MIDNIGHT.astimezone(tz)

    def get_response(url, **_kwargs):
        response = requests.Response()
        response.url = url
        response.status_code = 200
        games = [
            {
                "gameTimeUTC": "2026-12-13T03:00:00Z",
                "homeTeam": {"teamTricode": "ATL"},
                "awayTeam": {"teamTricode": "POR"},
            },
            {
                "gameTimeUTC": "2026-12-13T18:00:00Z",
                "homeTeam": {"teamTricode": "BOS"},
                "awayTeam": {"teamTricode": "NYK"},
            },
        ]
        response._content = json.dumps({"scoreboard": {"gameDate": "2026-12-13", "games": games}}).encode()
        return response

    session = requests.Session()
    monkeypatch.setattr(session, "get", get_response)
    monkeypatch.setattr(NBALiveHTTP, "_session", session)
    monkeypatch.setattr(sched, "datetime", FrozenDatetime)

    tipoffs, matchups = sched._try_live_scoreboard_for(SUNDAY, None)

    assert set(tipoffs) == {"BOS", "NYK"}
    assert set(matchups) == {"BOS", "NYK"}
