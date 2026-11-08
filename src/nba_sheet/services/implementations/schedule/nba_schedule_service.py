from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, Tuple
from zoneinfo import ZoneInfo

from nba_api.live.nba.endpoints import scoreboard as live_scoreboard
from nba_api.live.nba.library.http import NBALiveHTTP
from nba_api.stats.endpoints import scoreboardv2 as stats_scoreboard
from nba_api.stats.static import teams as teams_static

from nba_sheet import config as app_config

# Time zones
ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

# Optional: if you maintain any special-case tricode fixes, add here.
TEAM_ABBR_NORMALIZATIONS: Dict[str, str] = {
    # "PHO": "PHX",
    # "BRK": "BKN",
}


@dataclass(frozen=True)
class _CachePaths:
    root: Path
    file: Path


def _cache_paths_for(slate_date: date) -> _CachePaths:
    root = app_config.schedule_cache_dir_path()
    root.mkdir(parents=True, exist_ok=True)
    file = root / f"{slate_date.isoformat()}.json"
    return _CachePaths(root=root, file=file)


def _normalize_team_abbr(abbr: str) -> str:
    v = (abbr or "").strip().upper()
    return TEAM_ABBR_NORMALIZATIONS.get(v, v)


def _load_cached(paths_file: Path, logger: logging.Logger | None) -> Tuple[Dict[str, str], Dict[str, str]]:
    try:
        if paths_file.exists() and paths_file.stat().st_size > 0:
            with paths_file.open("r", encoding="utf-8") as f:
                data = json.load(f)
                tip_map = data.get("tipoffs", {})
                mat_map = data.get("matchups", {})
                if isinstance(tip_map, dict) and isinstance(mat_map, dict):
                    return tip_map, mat_map
    except Exception as ex:  # pragma: no cover
        if logger:
            logger.warning("Failed reading schedule cache %s: %s", paths_file, ex)
    return {}, {}


def _save_cached(
    paths_file: Path,
    tipoffs_iso: Dict[str, str],
    matchups: Dict[str, str],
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
    except Exception as ex:  # pragma: no cover
        if logger:
            logger.warning("Failed writing schedule cache %s: %s", paths_file, ex)


def _build_team_id_map() -> Dict[int, str]:
    """id -> TEAM_TRICODE (abbreviation)"""
    id_map: Dict[int, str] = {}
    for t in teams_static.get_teams():
        try:
            abbr = _normalize_team_abbr(str(t.get("abbreviation", "")))
            tid = int(t.get("id"))
            if abbr and tid:
                id_map[tid] = abbr
        except Exception:
            continue
    return id_map


def _record_game(
    tipoffs: Dict[str, datetime], matchups: Dict[str, str], home: str, away: str, dt_utc: datetime
) -> None:
    """Keep each team's earliest tipoff and its matchup."""
    matchup = f"{away}@{home}"
    for tm in (home, away):
        prev = tipoffs.get(tm)
        if prev is None or dt_utc < prev:
            tipoffs[tm] = dt_utc
            matchups[tm] = matchup


def _live_game_slot(game: dict) -> Tuple[str, str, datetime] | None:
    iso_utc = game.get("gameTimeUTC")  # e.g., '2025-10-27T23:30:00Z'
    if not iso_utc:
        return None
    try:
        dt_utc = datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone(UTC)
    except Exception:
        return None
    home = _normalize_team_abbr(game.get("homeTeam", {}).get("teamTricode", ""))
    away = _normalize_team_abbr(game.get("awayTeam", {}).get("teamTricode", ""))
    if not home or not away:
        return None
    return home, away, dt_utc


def _stats_row_game(row, slate_date: date, team_id_map) -> Tuple[str, str, datetime] | None:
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
    except Exception:
        return None
    try:
        home_id = int(row.get("HOME_TEAM_ID"))
        away_id = int(row.get("VISITOR_TEAM_ID"))
    except Exception:
        return None
    home = _normalize_team_abbr(team_id_map.get(home_id, ""))
    away = _normalize_team_abbr(team_id_map.get(away_id, ""))
    if not home or not away:
        return None
    return home, away, dt_utc


def _fresh_cached_schedule(paths, logger) -> Tuple[Dict[str, datetime], Dict[str, str]] | None:
    cached_tip_iso, cached_matchups = _load_cached(paths.file, logger)
    cache_age = None
    if paths.file.exists():
        cache_dt = datetime.fromtimestamp(paths.file.stat().st_mtime, timezone.utc)
        cache_age = (datetime.now(timezone.utc) - cache_dt).total_seconds()
    if cached_tip_iso and cached_matchups and cache_age is not None and cache_age <= 3600:
        try:
            tipoffs = {k: datetime.fromisoformat(v).astimezone(UTC) for k, v in cached_tip_iso.items()}
            return tipoffs, cached_matchups
        except Exception:
            # continue to refetch
            pass
    return None


def _try_live_scoreboard_for(
    slate_date: date, logger: logging.Logger | None
) -> Tuple[Dict[str, datetime], Dict[str, str]]:
    """
    Live endpoint (precise gameTimeUTC). Only valid for today's slate (ET).
    Returns ({TEAM: tipoff_utc_dt}, {TEAM: 'AWY@HOME'})
    """
    if slate_date != datetime.now(tz=ET).date():
        return {}, {}
    try:
        # The live CDN rejects requests without an nba.com Referer.
        sb = live_scoreboard.ScoreBoard(headers={**NBALiveHTTP.headers, "Referer": "https://www.nba.com/"})
        data = sb.get_dict()
        games = data.get("scoreboard", {}).get("games", []) or []
        tipoffs: Dict[str, datetime] = {}
        matchups: Dict[str, str] = {}
        for g in games:
            game = _live_game_slot(g)
            if game is not None:
                _record_game(tipoffs, matchups, *game)
        return tipoffs, matchups
    except Exception as ex:  # pragma: no cover
        if logger:
            logger.debug("live_scoreboard fallback: %s", ex)
        return {}, {}


def _try_stats_scoreboard_for(
    slate_date: date, logger: logging.Logger | None
) -> Tuple[Dict[str, datetime], Dict[str, str]]:
    """
    Stats endpoint for *any* date. Pre-game it includes GAME_STATUS_TEXT like '7:30 PM ET'.
    We parse that (ET) and convert to UTC. If time is missing or it's in-progress/final, skip.
    """
    tipoffs: Dict[str, datetime] = {}
    matchups: Dict[str, str] = {}
    try:
        fmt = slate_date.strftime("%m/%d/%Y")
        team_id_map = _build_team_id_map()
        sb = stats_scoreboard.ScoreboardV2(game_date=fmt, day_offset=0)
        df = sb.game_header.get_data_frame()
        for _, row in df.iterrows():
            game = _stats_row_game(row, slate_date, team_id_map)
            if game is not None:
                _record_game(tipoffs, matchups, *game)
    except Exception as ex:  # pragma: no cover
        if logger:
            logger.debug("stats_scoreboard fallback: %s", ex)
    return tipoffs, matchups


def get_team_tipoffs(slate_date: date, logger: logging.Logger | None = None) -> Dict[str, datetime]:
    """Public API: {TEAM: tipoff_utc_dt} with caching."""
    tip, _ = get_team_schedule(slate_date, logger=logger)
    return tip


def get_team_matchups(slate_date: date, logger: logging.Logger | None = None) -> Dict[str, str]:
    """Public API: {TEAM: 'AWY@HOME'} with caching."""
    _, mat = get_team_schedule(slate_date, logger=logger)
    return mat


def get_team_schedule(
    slate_date: date,
    logger: logging.Logger | None = None,
    cache_paths_for=None,
    live_fetch=None,
    stats_fetch=None,
) -> Tuple[Dict[str, datetime], Dict[str, str]]:
    """
    Unified fetch with cache:
      1) load cached
      2) try live (today)
      3) fall back to stats
      4) save cache
    """
    paths = (cache_paths_for or _cache_paths_for)(slate_date)
    cached = _fresh_cached_schedule(paths, logger)
    if cached is not None:
        return cached

    tipoffs, matchups = (live_fetch or _try_live_scoreboard_for)(slate_date, logger)
    if not tipoffs:
        tipoffs, matchups = (stats_fetch or _try_stats_scoreboard_for)(slate_date, logger)

    # Persist cache as ISO
    iso_map = {k: v.astimezone(UTC).isoformat() for k, v in tipoffs.items()}
    _save_cached(paths.file, iso_map, matchups, logger)
    return tipoffs, matchups
