"""Just after midnight the NBA live scoreboard still serves last night's games; they must not become today's slate."""

import json
import os
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import requests
from nba_api.live.nba.library.http import NBALiveHTTP

import nba_sheet.services.implementations.schedule.nba_schedule_service as sched
from nba_sheet.services.etr_cooldown import EtrCooldown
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
    os.utime(path, (JUST_AFTER_MIDNIGHT.timestamp(), JUST_AFTER_MIDNIGHT.timestamp()))  # written at the synthetic now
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
        now=JUST_AFTER_MIDNIGHT,
    )

    assert tipoffs == {"BOS": SUNDAY_EARLY}
    assert matchups == {"BOS": "NYK@BOS"}
    assert json.loads(path.read_text(encoding="utf-8"))["tipoffs"] == {"BOS": SUNDAY_EARLY.isoformat()}


def test_live_scoreboard_still_on_last_night_falls_through_to_stats(tmp_path, monkeypatch) -> None:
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

    assert sched._try_live_scoreboard_for(SUNDAY, None, now=JUST_AFTER_MIDNIGHT) == ({}, {})
    tipoffs, _ = sched.get_team_schedule(
        SUNDAY,
        cache_paths_for=_paths(tmp_path / "schedule.json"),
        stats_fetch=lambda *_: ({"BOS": SUNDAY_EARLY}, {"BOS": "NYK@BOS"}),
        now=JUST_AFTER_MIDNIGHT,
    )
    assert tipoffs == {"BOS": SUNDAY_EARLY}


def test_live_games_from_another_eastern_day_are_dropped_from_todays_board(monkeypatch) -> None:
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

    tipoffs, matchups = sched._try_live_scoreboard_for(SUNDAY, None, now=JUST_AFTER_MIDNIGHT)

    assert set(tipoffs) == {"BOS", "NYK"}
    assert set(matchups) == {"BOS", "NYK"}


def test_after_midnight_tip_in_prior_date_live_board_belongs_to_new_et_slate(monkeypatch, tmp_path) -> None:
    def get_response(url, **_kwargs):
        response = requests.Response()
        response.url = url
        response.status_code = 200
        games = [
            {
                "gameTimeUTC": "2026-12-13T04:30:00Z",
                "homeTeam": {"teamTricode": "ATL"},
                "awayTeam": {"teamTricode": "POR"},
            },
            {
                "gameTimeUTC": "2026-12-13T05:40:00Z",
                "homeTeam": {"teamTricode": "LAL"},
                "awayTeam": {"teamTricode": "LAC"},
            },
        ]
        response._content = json.dumps({"scoreboard": {"gameDate": "2026-12-12", "games": games}}).encode()
        return response

    session = requests.Session()
    monkeypatch.setattr(session, "get", get_response)
    monkeypatch.setattr(NBALiveHTTP, "_session", session)

    def stats_board(*, game_date, day_offset):
        assert (game_date, day_offset) == ("12/13/2026", 0)
        frame = pd.DataFrame(
            [
                {
                    "GAME_DATE_EST": "2026-12-13T00:00:00",
                    "GAME_STATUS_TEXT": "10:30 PM ET",
                    "HOME_TEAM_ID": 1610612738,
                    "VISITOR_TEAM_ID": 1610612752,
                },
                {
                    "GAME_DATE_EST": "2026-12-12T00:00:00",
                    "GAME_STATUS_TEXT": "11:30 PM ET",
                    "HOME_TEAM_ID": 1610612737,
                    "VISITOR_TEAM_ID": 1610612757,
                },
            ]
        )
        return SimpleNamespace(game_header=SimpleNamespace(get_data_frame=lambda: frame))

    monkeypatch.setattr(sched.stats_scoreboard, "ScoreboardV2", stats_board)
    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path / "schedule"))

    def slate(now: datetime):
        return resolve_slate_window(
            now, sched.read_cached_tipoffs, lambda day: sched.get_team_tipoffs_strict(day, now=now)
        )

    window = slate(JUST_AFTER_MIDNIGHT)

    assert window is not None
    assert window.slate_key == "2026-12-13"
    assert window.first_tip == datetime(2026, 12, 13, 5, 40, tzinfo=UTC)
    assert window.last_tip == SUNDAY_LATE
    path = tmp_path / "state.json"
    before = JUST_AFTER_MIDNIGHT - timedelta(minutes=5)
    assert EtrCooldown(path, lambda: before, slate, nba_scheduling=True).begin().category == "after_last_tip"
    new_day = EtrCooldown(path, lambda: JUST_AFTER_MIDNIGHT, slate, nba_scheduling=True).begin()
    assert (new_day.category, new_day.until) == ("nba_schedule", datetime(2026, 12, 13, 5, 10, tzinfo=UTC))
    assert not path.exists()


def test_production_slate_ignores_unverified_overnight_cache_after_stats_failure(tmp_path, monkeypatch) -> None:
    from nba_sheet.services.slate_window import production_slate_window

    monkeypatch.setenv("NBA_SHEET_SCHEDULE_CACHE_DIR", str(tmp_path))
    live_board = {
        "gameDate": "2026-12-12",
        "games": [
            {
                "gameTimeUTC": "2026-12-13T05:40:00Z",
                "homeTeam": {"teamTricode": "LAL"},
                "awayTeam": {"teamTricode": "LAC"},
            }
        ],
    }
    monkeypatch.setattr(
        sched.live_scoreboard, "ScoreBoard", lambda **_: SimpleNamespace(get_dict=lambda: {"scoreboard": live_board})
    )

    def stats_offline(**_):
        raise OSError("stats unavailable")

    monkeypatch.setattr(sched.stats_scoreboard, "ScoreboardV2", stats_offline)
    assert set(sched.get_team_tipoffs(SUNDAY, now=JUST_AFTER_MIDNIGHT)) == {"LAL", "LAC"}
    assert not sched.read_cached_tipoffs(SUNDAY, require_complete=True)

    def stats_restored(**_):
        frame = pd.DataFrame(
            [
                {
                    "GAME_DATE_EST": "2026-12-13",
                    "GAME_STATUS_TEXT": "10:30 PM ET",
                    "HOME_TEAM_ID": 1610612738,
                    "VISITOR_TEAM_ID": 1610612752,
                }
            ]
        )
        return SimpleNamespace(game_header=SimpleNamespace(get_data_frame=lambda: frame))

    monkeypatch.setattr(sched.stats_scoreboard, "ScoreboardV2", stats_restored)
    slate = production_slate_window(JUST_AFTER_MIDNIGHT)

    assert slate is not None
    assert slate.last_tip == SUNDAY_LATE
    assert set(sched.read_cached_tipoffs(SUNDAY, require_complete=True)) == {"LAC", "LAL", "BOS", "NYK"}
