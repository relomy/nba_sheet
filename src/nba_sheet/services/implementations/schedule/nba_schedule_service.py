from __future__ import annotations

import contextlib
import json
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

from nba_api.live.nba.endpoints import scoreboard as live_scoreboard
from nba_api.live.nba.library.http import NBALiveHTTP
from nba_api.stats.endpoints import scoreboardv2 as stats_scoreboard
from nba_api.stats.static import teams as teams_static

from nba_sheet import config as app_config

# Time zones
ET = ZoneInfo("America/New_York")

# What a scoreboard fetch can raise: network/IO failures (requests errors are OSErrors), bad JSON or
# unexpected payload shapes (including nba_api result-set indexing). Callers fall back to the next source.
_FETCH_ERRORS = (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError)

# Optional: if you maintain any special-case tricode fixes, add here.
TEAM_ABBR_NORMALIZATIONS: dict[str, str] = {
    # "PHO": "PHX",
    # "BRK": "BKN",
}


@dataclass(frozen=True)
class _CachePaths:
    root: Path
    file: Path


def _cache_filename(slate_date: date, require_complete: bool) -> str:
    suffix = ".complete.json" if require_complete else ".json"
    return f"{slate_date.isoformat()}{suffix}"


def _cache_paths_for(slate_date: date, *, require_complete: bool = False) -> _CachePaths:
    root = app_config.schedule_cache_dir_path()
    root.mkdir(parents=True, exist_ok=True)
    file = root / _cache_filename(slate_date, require_complete)
    return _CachePaths(root=root, file=file)


def _normalize_team_abbr(abbr: str) -> str:
    v = (abbr or "").strip().upper()
    return TEAM_ABBR_NORMALIZATIONS.get(v, v)


def _load_cached(paths_file: Path, logger: logging.Logger | None) -> tuple[dict[str, str], dict[str, str]]:
    try:
        if paths_file.exists() and paths_file.stat().st_size > 0:
            with paths_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
                tip_map = data.get("tipoffs", {})
                mat_map = data.get("matchups", {})
                if isinstance(tip_map, dict) and isinstance(mat_map, dict):
                    return tip_map, mat_map
    except (OSError, ValueError, AttributeError) as ex:  # pragma: no cover
        if logger:
            logger.warning("Failed reading schedule cache %s: %s", paths_file, ex)
    return {}, {}


def _save_cached(
    paths_file: Path,
    tipoffs_iso: dict[str, str],
    matchups: dict[str, str],
    logger: logging.Logger | None,
) -> None:
    try:
        with paths_file.open("w", encoding="utf-8") as f:
            json.dump(
                {"tipoffs": tipoffs_iso, "matchups": matchups},
                f,
                ensure_ascii=False,
                indent=2,
            )
    except (OSError, TypeError) as ex:  # pragma: no cover
        if logger:
            logger.warning("Failed writing schedule cache %s: %s", paths_file, ex)


def _build_team_id_map() -> dict[int, str]:
    """id -> TEAM_TRICODE (abbreviation)"""
    id_map: dict[int, str] = {}
    for t in teams_static.get_teams():
        with contextlib.suppress(TypeError, ValueError):  # skip malformed team entries
            abbr = _normalize_team_abbr(str(t.get("abbreviation", "")))
            tid = int(t.get("id"))
            if abbr and tid:
                id_map[tid] = abbr
    return id_map


def _record_game(
    tipoffs: dict[str, datetime], matchups: dict[str, str], home: str, away: str, dt_utc: datetime
) -> None:
    """Keep each team's earliest tipoff and its matchup."""
    matchup = f"{away}@{home}"
    for tm in (home, away):
        prev = tipoffs.get(tm)
        if prev is None or dt_utc < prev:
            tipoffs[tm] = dt_utc
            matchups[tm] = matchup


def _live_game_slot(game: dict) -> tuple[str, str, datetime] | None:
    iso_utc = game.get("gameTimeUTC")  # e.g., '2025-10-27T23:30:00Z'
    if not iso_utc:
        return None
    try:
        dt_utc = datetime.fromisoformat(iso_utc).astimezone(UTC)
    except (ValueError, TypeError):
        return None
    home = _normalize_team_abbr(game.get("homeTeam", {}).get("teamTricode", ""))
    away = _normalize_team_abbr(game.get("awayTeam", {}).get("teamTricode", ""))
    if not home or not away:
        return None
    return home, away, dt_utc


def _stats_row_game(row, slate_date: date, team_id_map) -> tuple[str, str, datetime] | None:
    txt = str(row.get("GAME_STATUS_TEXT", "") or "").strip().upper()
    # Only handle '7:30 PM ET' style. Ignore 'FINAL', 'HALFTIME', etc.
    if not txt or "ET" not in txt or any(w in txt for w in ("FINAL", "HALF", "Q", "OT")):
        return None
    try:
        tstr = txt.replace("ET", "").strip()  # '7:30 PM'
        dt_local = datetime.strptime(tstr, "%I:%M %p").replace(
            year=slate_date.year,
            month=slate_date.month,
            day=slate_date.day,
            tzinfo=ET,
        )
        dt_utc = dt_local.astimezone(UTC)
    except ValueError:
        return None
    try:
        home_id = int(row.get("HOME_TEAM_ID"))
        away_id = int(row.get("VISITOR_TEAM_ID"))
    except (TypeError, ValueError):
        return None
    home = _normalize_team_abbr(team_id_map.get(home_id, ""))
    away = _normalize_team_abbr(team_id_map.get(away_id, ""))
    if not home or not away:
        return None
    return home, away, dt_utc


def _only_slate_day(
    slate_date: date, tipoffs: dict[str, datetime], matchups: dict[str, str]
) -> tuple[dict[str, datetime], dict[str, str]]:
    """Keep tipoffs whose Eastern date is `slate_date` (not UTC: a 10:30 PM ET tip is next-day UTC), and their matchups."""
    kept = {tm: dt for tm, dt in tipoffs.items() if dt.astimezone(ET).date() == slate_date}
    return kept, {tm: m for tm, m in matchups.items() if tm in kept}


def read_cached_tipoffs(
    slate_date: date, logger: logging.Logger | None = None, *, require_complete: bool = False
) -> dict[str, datetime]:
    """{TEAM: tipoff_utc_dt} from the day's cache file: no age check, no network, no writes. Other days' games are dropped."""
    paths_file = app_config.schedule_cache_dir_path() / _cache_filename(slate_date, require_complete)
    cached_tip_iso, _ = _load_cached(paths_file, logger)
    try:
        tipoffs = {k: datetime.fromisoformat(v).astimezone(UTC) for k, v in cached_tip_iso.items()}
    except (ValueError, TypeError, AttributeError) as ex:
        if logger:
            logger.warning("Unreadable tipoff in schedule cache %s: %s", paths_file, ex)
        return {}
    return _only_slate_day(slate_date, tipoffs, {})[0]


def _cache_age_seconds(path: Path, now: datetime) -> float | None:
    if not path.exists():
        return None
    return (now - datetime.fromtimestamp(path.stat().st_mtime, UTC)).total_seconds()


def _fresh_cached_schedule(
    slate_date: date, paths, logger, now: datetime
) -> tuple[dict[str, datetime], dict[str, str]] | None:
    cached_tip_iso, cached_matchups = _load_cached(paths.file, logger)
    cache_age = _cache_age_seconds(paths.file, now)
    if cached_tip_iso and cached_matchups and cache_age is not None and cache_age <= 3600:
        with contextlib.suppress(ValueError, TypeError):  # unreadable cached times: refetch
            tipoffs = {k: datetime.fromisoformat(v).astimezone(UTC) for k, v in cached_tip_iso.items()}
            tipoffs, matchups = _only_slate_day(slate_date, tipoffs, cached_matchups)
            if tipoffs:  # a wrong-day cache (e.g. yesterday's games) is a miss
                return tipoffs, matchups
    return None


def _live_board_games(board: dict, slate_date: date) -> tuple[dict[str, datetime], dict[str, str]]:
    """Select by each game's Eastern tip date, even while the live board's date is still yesterday."""
    tipoffs: dict[str, datetime] = {}
    matchups: dict[str, str] = {}
    for g in board.get("games", []) or []:
        game = _live_game_slot(g)
        if game is not None and game[2].astimezone(ET).date() == slate_date:
            _record_game(tipoffs, matchups, *game)
    return tipoffs, matchups


def _try_live_scoreboard_for(
    slate_date: date, logger: logging.Logger | None, *, now: datetime, stale_board_stats=None
) -> tuple[dict[str, datetime], dict[str, str]]:
    """
    Live endpoint (precise gameTimeUTC). Only valid for today's slate (ET).
    Returns ({TEAM: tipoff_utc_dt}, {TEAM: 'AWY@HOME'})
    """
    if slate_date != now.astimezone(ET).date():
        return {}, {}
    try:
        # The live CDN rejects requests without an nba.com Referer.
        sb = live_scoreboard.ScoreBoard(headers={**NBALiveHTTP.headers, "Referer": "https://www.nba.com/"})
        board = sb.get_dict().get("scoreboard", {})
        tipoffs, matchups = _live_board_games(board, slate_date)
    except _FETCH_ERRORS as ex:  # pragma: no cover
        if logger:
            logger.debug("live_scoreboard fallback: %s", ex)
        return {}, {}
    return _complete_stale_live_board(board, slate_date, tipoffs, matchups, stale_board_stats, logger)


def _complete_stale_live_board(board, slate_date, tipoffs, matchups, stats_fetch, logger):
    """An overnight game on yesterday's live board cannot stand in for today's full schedule."""
    if stats_fetch is not None and tipoffs and board.get("gameDate") != slate_date.isoformat():
        stats_tipoffs, stats_matchups = stats_fetch(slate_date, logger)
        return stats_tipoffs | tipoffs, stats_matchups | matchups
    return tipoffs, matchups


def _stats_row_is_other_day(row, slate_date: date) -> bool:
    game_date = row.get("GAME_DATE_EST")
    return bool(game_date) and datetime.fromisoformat(str(game_date)).date() != slate_date


def _stats_scoreboard_raw(
    slate_date: date, *, require_tipoffs: bool = False
) -> tuple[dict[str, datetime], dict[str, str]]:
    """
    Stats endpoint for *any* date. Pre-game it includes GAME_STATUS_TEXT like '7:30 PM ET'.
    We parse that (ET) and convert to UTC. If time is missing or it's in-progress/final, skip.
    """
    tipoffs: dict[str, datetime] = {}
    matchups: dict[str, str] = {}
    fmt = slate_date.strftime("%m/%d/%Y")
    team_id_map = _build_team_id_map()
    sb = stats_scoreboard.ScoreboardV2(game_date=fmt, day_offset=0)
    df = sb.game_header.get_data_frame()
    for _, row in df.iterrows():
        if _stats_row_is_other_day(row, slate_date):
            continue
        game = _stats_row_game(row, slate_date, team_id_map)
        if game is not None:
            _record_game(tipoffs, matchups, *game)
        elif require_tipoffs:
            raise ValueError("NBA stats scoreboard has a game without a usable scheduled tip.")
    return tipoffs, matchups


def _try_stats_scoreboard_for(
    slate_date: date, logger: logging.Logger | None
) -> tuple[dict[str, datetime], dict[str, str]]:
    """The stats scoreboard, or nothing when it fails (so a failure reads as no games)."""
    try:
        return _stats_scoreboard_raw(slate_date)
    except _FETCH_ERRORS as ex:  # pragma: no cover
        if logger:
            logger.debug("stats_scoreboard fallback: %s", ex)
        return {}, {}


def _strict_stats_scoreboard_for(slate_date: date, _logger: logging.Logger | None):
    return _stats_scoreboard_raw(slate_date, require_tipoffs=True)


def _default_stats_fetch(require_complete: bool):
    return _strict_stats_scoreboard_for if require_complete else _try_stats_scoreboard_for


def get_team_tipoffs(slate_date: date, logger: logging.Logger | None = None, *, now: datetime) -> dict[str, datetime]:
    """Public API: {TEAM: tipoff_utc_dt} with caching."""
    tip, _ = get_team_schedule(slate_date, logger=logger, now=now)
    return tip


def get_team_tipoffs_strict(
    slate_date: date, logger: logging.Logger | None = None, *, now: datetime
) -> dict[str, datetime]:
    """Require a readable stats schedule when the live scoreboard supplies no tipoffs."""
    tip, _ = get_team_schedule(slate_date, logger=logger, now=now, require_complete=True)
    return tip


def get_team_matchups(slate_date: date, logger: logging.Logger | None = None, *, now: datetime) -> dict[str, str]:
    """Public API: {TEAM: 'AWY@HOME'} with caching."""
    _, mat = get_team_schedule(slate_date, logger=logger, now=now)
    return mat


def get_team_schedule(
    slate_date: date,
    logger: logging.Logger | None = None,
    cache_paths_for=None,
    live_fetch=None,
    stats_fetch=None,
    *,
    now: datetime,
    require_complete: bool = False,
) -> tuple[dict[str, datetime], dict[str, str]]:
    """
    Unified fetch with cache:
      1) load cached
      2) try live (today)
      3) fall back to stats
      4) save cache
    """
    paths = (cache_paths_for or partial(_cache_paths_for, require_complete=require_complete))(slate_date)
    cached = _fresh_cached_schedule(slate_date, paths, logger, now)
    if cached is not None:
        return cached

    stats = stats_fetch or _default_stats_fetch(require_complete)
    live = live_fetch or partial(_try_live_scoreboard_for, now=now, stale_board_stats=stats)
    tipoffs, matchups = live(slate_date, logger)
    if not tipoffs:
        tipoffs, matchups = stats(slate_date, logger)

    # Persist cache as ISO
    iso_map = {k: v.astimezone(UTC).isoformat() for k, v in tipoffs.items()}
    _save_cached(paths.file, iso_map, matchups, logger)
    return tipoffs, matchups
