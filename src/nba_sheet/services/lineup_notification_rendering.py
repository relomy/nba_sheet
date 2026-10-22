from __future__ import annotations

import json
import logging
import unicodedata
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, timezone
from functools import lru_cache

from nba_sheet import config as app_config
from nba_sheet.services.discord_notification_builder import MOBILE_LINE_WIDTH

logger = logging.getLogger(__name__)


def display_width(text: str) -> int:
    width = 0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


def signed(value: float, spec: str) -> str:
    """``+4.1`` or ``−0.6``: always signed, with a U+2212 minus."""
    return format(value, f"+{spec}").replace("-", "−")


def pad_display(text: str, target: int) -> str:
    pad = target - display_width(text)
    if pad <= 0:
        return text
    return text + (" " * pad)


def truncate_display(text: str, width: int) -> str:
    """``text`` cut to ``width`` columns, ending in ``…`` when it was cut."""
    if display_width(text) <= width:
        return text
    kept = text[: max(width - 1, 0)]
    while kept and display_width(kept) > width - 1:
        kept = kept[:-1]
    return kept + "…" if width >= 1 else ""


def fit_name_column(rows: list[tuple[str, str, str]]) -> list[str]:
    """Join ``(before, name, after)`` rows into lines of at most ``MOBILE_LINE_WIDTH`` columns.

    ``before`` and ``after`` are the other cells, already formatted. The name column is as wide as the
    longest name, but only as wide as the widest row's other cells leave room for; longer names are
    truncated with ``…``. Names are padded to the column so ``after`` lines up.
    """
    fixed_width = max((display_width(before) + display_width(after) for before, _name, after in rows), default=0)
    longest = max((display_width(name) for _before, name, _after in rows), default=0)
    name_width = min(longest, MOBILE_LINE_WIDTH - fixed_width)
    return [
        f"{before}{pad_display(truncate_display(name, name_width), name_width)}{after}" for before, name, after in rows
    ]


_NAME_SUFFIXES = {"JR", "SR", "II", "III", "IV", "V"}


def last_name(name: str) -> str:
    shortcuts = _load_name_shortcuts()
    if name in shortcuts:
        return shortcuts[name]
    parts = [p for p in name.replace(".", " ").split() if p]
    if len(parts) >= 3 and parts[-1].upper() in _NAME_SUFFIXES:
        return parts[-2]
    return parts[-1] if parts else name


def _given_name(name: str) -> str:
    """The part of ``name`` before its last name (empty for a single-word name or a shortcut)."""
    last = last_name(name)
    index = name.rfind(last)
    return name[:index].strip() if index > 0 else ""


def _initial_form(name: str, last: str) -> str:
    return f"{_given_name(name)[:1]}.{last}"


def _group_display_names(last: str, group: list[str]) -> dict[str, str]:
    """Display names for the names that share the last-name display ``last``."""
    shortcuts = _load_name_shortcuts()
    clashing = [name for name in group if name not in shortcuts and _given_name(name)] if len(group) > 1 else []
    initial_counts = Counter(_initial_form(name, last) for name in clashing)
    result = dict.fromkeys(group, last)
    for name in clashing:
        initial_form = _initial_form(name, last)
        result[name] = initial_form if initial_counts[initial_form] == 1 else f"{_given_name(name)} {last}"
    return result


def display_names(names: Iterable[str]) -> dict[str, str]:
    """Each name's display form, using the shortest form that is unique within ``names``.

    A last name shared with another name becomes first initial + last name (``K.Williams``), or the
    full first name + last name (``Jalen Williams``) when the initials also match. Name shortcuts
    are used as-is, and names without a clash keep ``last_name``.
    """
    groups: dict[str, list[str]] = {}
    for name in dict.fromkeys(names):
        groups.setdefault(last_name(name), []).append(name)
    result: dict[str, str] = {}
    for last, group in groups.items():
        result.update(_group_display_names(last, group))
    return result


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
        return "?"
    try:
        tipoff = datetime.strptime(value, "%Y-%m-%d %H:%M")
    except ValueError:
        return "?"
    hour = tipoff.strftime("%I").lstrip("0") or "0"
    minute = tipoff.strftime("%M")
    return f"{hour}{minute}"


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
