from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache

from nba_sheet import config as app_config
from nba_sheet.services.types import LineupEntry

logger = logging.getLogger(__name__)

_DELTA_PATTERN = re.compile(r"\((?P<emoji>🟢|🔻)\s*(?P<value>[+-]?\d+(?:\.\d+)?)\s+(?P<label>Pts|Min)\)")


def parse_delta(delta_str: str) -> tuple[str | None, float | None]:
    if not delta_str:
        return None, None
    match = _DELTA_PATTERN.search(delta_str)
    if not match:
        return None, None
    return match.group("emoji"), float(match.group("value"))


def format_delta_value(emoji: str | None, value: float | None) -> str:
    if value is None:
        return ""
    if emoji:
        return f"{emoji}{value:+.1f}"
    return f"{value:+.1f}"


def display_width(text: str) -> int:
    width = 0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


def pad_display(text: str, target: int) -> str:
    pad = target - display_width(text)
    if pad <= 0:
        return text
    return text + (" " * pad)


def short_name(name: str) -> str:
    shortcuts = _load_name_shortcuts()
    if name in shortcuts:
        return shortcuts[name]
    parts = [p for p in name.replace(".", " ").split() if p]
    if len(parts) >= 2:
        suffixes = {"JR", "SR", "II", "III", "IV", "V"}
        last = parts[-1]
        if last.upper() in suffixes and len(parts) >= 3:
            return f"{parts[0][0]}. {parts[-2]} {last}"
        return f"{parts[0][0]}. {parts[-1]}"
    return name


def short_position(position: str) -> str:
    return "UT" if position == "UTIL" else position


def team_initials(team: str | None) -> str:
    if not team:
        return ""
    team_str = str(team).strip()
    if not team_str:
        return ""
    if len(team_str) == 3 and team_str.isalpha():
        return team_str.upper()
    team_map = {
        "Atlanta Hawks": "ATL",
        "Boston Celtics": "BOS",
        "Brooklyn Nets": "BKN",
        "Charlotte Hornets": "CHA",
        "Chicago Bulls": "CHI",
        "Cleveland Cavaliers": "CLE",
        "Dallas Mavericks": "DAL",
        "Denver Nuggets": "DEN",
        "Detroit Pistons": "DET",
        "Golden State Warriors": "GSW",
        "Houston Rockets": "HOU",
        "Indiana Pacers": "IND",
        "LA Clippers": "LAC",
        "Los Angeles Clippers": "LAC",
        "Los Angeles Lakers": "LAL",
        "LA Lakers": "LAL",
        "Memphis Grizzlies": "MEM",
        "Miami Heat": "MIA",
        "Milwaukee Bucks": "MIL",
        "Minnesota Timberwolves": "MIN",
        "New Orleans Pelicans": "NOP",
        "New York Knicks": "NYK",
        "Oklahoma City Thunder": "OKC",
        "Orlando Magic": "ORL",
        "Philadelphia 76ers": "PHI",
        "Phoenix Suns": "PHX",
        "Portland Trail Blazers": "POR",
        "Sacramento Kings": "SAC",
        "San Antonio Spurs": "SAS",
        "Toronto Raptors": "TOR",
        "Utah Jazz": "UTA",
        "Washington Wizards": "WAS",
    }
    if team_str in team_map:
        return team_map[team_str]
    parts = [p for p in team_str.replace(".", " ").split() if p]
    if not parts:
        return ""
    return "".join(p[0].upper() for p in parts)


def format_salary(value: float | None) -> str:
    if value is None:
        return ""
    try:
        salary = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(round(salary)))


@lru_cache(maxsize=1)
def _load_name_shortcuts() -> dict[str, str]:
    path = str(app_config.name_shortcuts_path())
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
            if isinstance(data, dict):
                return {str(k): str(v) for k, v in data.items()}
    except FileNotFoundError:
        logger.debug("Name shortcuts file not found: %s", path)
    except Exception as exc:
        logger.warning("Failed to load name shortcuts: %s", exc)
    return {}


def compact_tipoff(value: str | None) -> str:
    if not value:
        return ""
    try:
        tipoff = datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return ""
    hour = tipoff.strftime("%I").lstrip("0") or "0"
    minute = tipoff.strftime("%M")
    suffix = tipoff.strftime("%p").lower()[0]
    return f"{hour}{minute}{suffix}"


def build_lineup_table(new_lineup: list[LineupEntry], metric: str, position_order: list[str]) -> list[str]:
    rows: list[dict[str, str]] = []
    for player in sorted(new_lineup, key=lambda x: position_order.index(x["Position"])):
        rows.append(
            {
                "PS": short_position(player["Position"]),
                "PLAYER": short_name(player["Name"]),
                "TEAM": team_initials(player.get("Team")),
                "TIP": compact_tipoff(player.get("Tipoff (ET)")),
                "SAL": format_salary(player.get("Salary")),
                "PTS": f"{player[metric]:.1f}",
            }
        )
    headers = ["PS", "PLAYER", "TEAM", "TIP", "SAL", "PTS"]
    widths = {h: len(h) for h in headers}
    for row in rows:
        widths["PS"] = max(widths["PS"], len(row["PS"]))
        widths["PLAYER"] = max(widths["PLAYER"], len(row["PLAYER"]))
        widths["TEAM"] = max(widths["TEAM"], len(row["TEAM"]))
        widths["TIP"] = max(widths["TIP"], len(row["TIP"]))
        widths["SAL"] = max(widths["SAL"], len(row["SAL"]))
        widths["PTS"] = max(widths["PTS"], len(row["PTS"]))

    lines = [
        f"{headers[0]:<{widths['PS']}}  "
        f"{headers[1]:<{widths['PLAYER']}}  "
        f"{headers[2]:<{widths['TEAM']}}  "
        f"{headers[3]:<{widths['TIP']}}  "
        f"{headers[4]:>{widths['SAL']}}  "
        f"{headers[5]:>{widths['PTS']}}"
    ]
    for row in rows:
        lines.append(
            f"{row['PS']:<{widths['PS']}}  "
            f"{row['PLAYER']:<{widths['PLAYER']}}  "
            f"{row['TEAM']:<{widths['TEAM']}}  "
            f"{row['TIP']:<{widths['TIP']}}  "
            f"{row['SAL']:>{widths['SAL']}}  "
            f"{row['PTS']:>{widths['PTS']}}"
        )
    return lines


def format_relative_age(updated_at: datetime | None, now: datetime | None = None) -> str:
    if updated_at is None:
        return "n/a"
    if now is None:
        now = datetime.now(timezone.utc)
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    seconds = max(0, int((now - updated_at).total_seconds()))
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"
