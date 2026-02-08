import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from functools import lru_cache
from typing import Dict, List, Optional, Tuple

from services.player_deltas_service import PlayerDeltas, update_and_get_player_deltas

logger = logging.getLogger(__name__)


def _player_identity(player: Dict) -> Optional[str]:
    name = player.get("Name")
    if name is None:
        return None
    return f"Name:{name}"


def _normalize_salary(value: object) -> Optional[float]:
    if value is None:
        return None
    try:
        salary = float(value)
    except (TypeError, ValueError):
        return None
    if salary.is_integer():
        return float(int(salary))
    return salary


def canonical_lineup_key(lineup: List[Dict]) -> Optional[Tuple[Tuple[str, float], ...]]:
    if not lineup:
        return None
    normalized: List[Tuple[str, float]] = []
    for player in lineup:
        player_key = _player_identity(player)
        if player_key is None:
            return None
        salary = _normalize_salary(player.get("Salary"))
        if salary is None:
            return None
        normalized.append((player_key, salary))
    return tuple(sorted(normalized))


def lineups_effectively_same(a: List[Dict], b: List[Dict]) -> bool:
    key_a = canonical_lineup_key(a)
    key_b = canonical_lineup_key(b)
    if key_a is None or key_b is None:
        return False
    return key_a == key_b


def generate_change_summary(changes: List[Dict], required_players=None):
    """
    Generate a summary of lineup changes, including position changes and required players.

    Args:
        changes (List[Dict]): A list of detected changes in the lineup.
        required_players (List[str]): A list of required players, if any.

    Returns:
        str: A formatted notification message.
    """
    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    summary = []

    metric_display_map = {
        "ETR DK Points": "ETR",
        "FL DK Points": "FL",
        "Averaged DK Points": "ETR/FL Averaged",
    }

    for change in changes:
        metric = change["metric"]
        delta_metric = metric
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])
        old_lineup = change.get("old_lineup", [])

        # Compute deltas for new + removed players
        delta_input_players = new_lineup + removed
        deltas_dict = update_and_get_player_deltas(delta_input_players, delta_metric)

        display_name = metric_display_map.get(metric, metric)
        summary.append(f"**🚨 {display_name} Opto changed! 🚨**\n")

        # create dictionaries of added and removed players
        removed_dict = {player["Name"]: player for player in removed}
        added_dict = {player["Name"]: player for player in added}
        position_changes = []

        # create dictionaries of previous and new lineup positions
        old_positions = {player["Name"]: player["Position"] for player in old_lineup}
        new_positions = {player["Name"]: player["Position"] for player in new_lineup}

        # compare old lineup vs new lineup to detect position changes
        for player_name, new_position in new_positions.items():
            if player_name in old_positions:
                old_position = old_positions[player_name]

                # flag all position changes, including UTIL moves
                if old_position != new_position:
                    position_changes.append((player_name, old_position, new_position))

        # group remaining added and removed players by position
        grouped_changes = {}
        for player in added_dict.values():
            position = player["Position"]
            grouped_changes.setdefault(position, {"added": [], "removed": []})
            grouped_changes[position]["added"].append(player)

        for player in removed_dict.values():
            position = player["Position"]
            grouped_changes.setdefault(position, {"added": [], "removed": []})
            grouped_changes[position]["removed"].append(player)

        # sort by position order
        sorted_positions = sorted(grouped_changes.keys(), key=position_order.index)

        # display added and removed players by position
        for position in sorted_positions:
            changes_for_position = grouped_changes[position]
            added_players = changes_for_position["added"]
            removed_players = changes_for_position["removed"]

            if added_players or removed_players:
                summary.append(f"**📌 {position}:**")
                for player in added_players:
                    delta = deltas_dict.get(player["Name"], PlayerDeltas())
                    summary.append(
                        f"  ➕ **Added:** {player['Name']} "
                        f"(*Sal: ${player['Salary']}, Pts: {player[metric]:.1f}{delta.points}, "
                        f"Mins: {player['Minutes']:.1f}{delta.minutes}*)"
                    )
                for player in removed_players:
                    delta = deltas_dict.get(player["Name"], PlayerDeltas())
                    summary.append(
                        f"  ➖ **Removed:** {player['Name']} "
                        f"(*Sal: ${player['Salary']}, Pts: {player[metric]:.1f}{delta.points}, "
                        f"Mins: {player['Minutes']:.1f}{delta.minutes}*)"
                    )

        if position_changes:
            summary.append("\n**🔄 Position Changes:**")
            for player_name, old_pos, new_pos in position_changes:
                summary.append(f"   **Moved:** {player_name} (*{old_pos} → {new_pos}*)")

        summary.append("\n**📝 Updated Full Lineup:**")
        sorted_lineup = sorted(
            new_lineup, key=lambda x: position_order.index(x["Position"])
        )

        total_points = 0
        total_salary = 0

        for player in sorted_lineup:
            total_points += player[metric]
            total_salary += player["Salary"]
            delta = deltas_dict.get(player["Name"], PlayerDeltas())
            summary.append(
                f"- **{player['Position']}: {player['Name']}** "
                f"(*Sal: ${player['Salary']}, {metric}: {player[metric]:.1f}{delta.points}, "
                f"Mins: {player['Minutes']:.1f}{delta.minutes}*)"
            )

        summary.append("\n**🏀 Lineup Summary:**")

        # calculate deltas if old lineup exists
        old_total_points = 0
        old_total_salary = 0
        delta_points = 0
        delta_salary = 0
        if old_lineup:
            old_total_points = sum(player[metric] for player in old_lineup)
            old_total_salary = sum(player["Salary"] for player in old_lineup)
            delta_points = total_points - old_total_points
            delta_salary = total_salary - old_total_salary

        summary.append(
            f"- **Total {metric}: {total_points:.1f}{f' ({delta_points:+.1f})' if delta_points != 0 else ''}**"
        )
        summary.append(
            f"- **Total Salary: ${total_salary:,}{f' ({delta_salary:+,})' if delta_salary != 0 else ''}**"
        )

    if required_players:
        summary.append("\n**🔹 Required Players:**")
        for player in required_players:
            summary.append(f"- **{player}** ✅ (specified in sheet)")

    summary.append("")
    return "\n".join(summary)


_DELTA_PATTERN = re.compile(
    r"\((?P<emoji>🟢|🔻)\s*(?P<value>[+-]?\d+(?:\.\d+)?)\s+(?P<label>Pts|Min)\)"
)


def _parse_delta(delta_str: str) -> Tuple[Optional[str], Optional[float]]:
    if not delta_str:
        return None, None
    match = _DELTA_PATTERN.search(delta_str)
    if not match:
        return None, None
    return match.group("emoji"), float(match.group("value"))


def _format_delta_value(emoji: Optional[str], value: Optional[float]) -> str:
    if value is None:
        return ""
    if emoji:
        return f"{emoji}{value:+.1f}"
    return f"{value:+.1f}"


def _display_width(text: str) -> int:
    width = 0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


def _pad_display(text: str, target: int) -> str:
    pad = target - _display_width(text)
    if pad <= 0:
        return text
    return text + (" " * pad)


def _short_name(name: str) -> str:
    shortcuts = _load_name_shortcuts()
    if name in shortcuts:
        return shortcuts[name]
    parts = [p for p in name.replace(".", " ").split() if p]
    if len(parts) >= 2:
        suffixes = {"JR", "SR", "II", "III", "IV", "V"}
        last = parts[-1]
        if last.upper() in suffixes and len(parts) >= 3:
            first = parts[0][0]
            base_last = parts[-2]
            return f"{first}. {base_last} {last}"
        first = parts[0][0]
        last = parts[-1]
        return f"{first}. {last}"
    return name


def _short_position(position: str) -> str:
    return "UT" if position == "UTIL" else position


def _team_initials(team: Optional[str]) -> str:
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


def _format_salary(value: Optional[float]) -> str:
    if value is None:
        return ""
    try:
        salary = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(round(salary)))


@lru_cache(maxsize=1)
def _load_name_shortcuts() -> Dict[str, str]:
    path = "name_shortcuts.json"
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


def _build_lineup_table(
    new_lineup: List[Dict],
    deltas_dict: Dict[str, PlayerDeltas],
    metric: str,
    position_order: List[str],
) -> List[str]:
    rows = []
    for player in sorted(new_lineup, key=lambda x: position_order.index(x["Position"])):
        rows.append(
            {
                "POS": _short_position(player["Position"]),
                "PLAYER": _short_name(player["Name"]),
                "TEAM": _team_initials(player.get("Team")),
                "SAL": _format_salary(player.get("Salary")),
                "PTS": f"{player[metric]:.1f}",
            }
        )
    headers = ["POS", "PLAYER", "TEAM", "SAL", "PTS"]

    widths = {h: len(h) for h in headers}
    for row in rows:
        widths["POS"] = max(widths["POS"], len(row["POS"]))
        widths["PLAYER"] = max(widths["PLAYER"], len(row["PLAYER"]))
        widths["TEAM"] = max(widths["TEAM"], len(row["TEAM"]))
        widths["SAL"] = max(widths["SAL"], len(row["SAL"]))
        widths["PTS"] = max(widths["PTS"], len(row["PTS"]))

    lines = []
    header_line = (
        f"{headers[0]:<{widths['POS']}}  "
        f"{headers[1]:<{widths['PLAYER']}}  "
        f"{headers[2]:<{widths['TEAM']}}  "
        f"{headers[3]:>{widths['SAL']}}  "
        f"{headers[4]:>{widths['PTS']}}"
    )
    lines.append(header_line)

    for row in rows:
        line = (
            f"{row['POS']:<{widths['POS']}}  "
            f"{row['PLAYER']:<{widths['PLAYER']}}  "
            f"{row['TEAM']:<{widths['TEAM']}}  "
            f"{row['SAL']:>{widths['SAL']}}  "
            f"{row['PTS']:>{widths['PTS']}}"
        )
        lines.append(line)

    return lines


def _format_relative_age(
    updated_at: Optional[datetime], now: Optional[datetime] = None
) -> str:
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


def generate_compact_change_notifications(
    changes: List[Dict],
    required_players=None,
    ignored_players=None,
    constraint_conflicts=None,
    etr_last_updated: Optional[datetime] = None,
    flabs_last_updated: Optional[datetime] = None,
    now: Optional[datetime] = None,
) -> List[str]:
    position_order = ["PG", "SG", "SF", "PF", "C", "G", "F", "UTIL"]
    metric_display_map = {
        "ETR DK Points": "ETR",
        "FL DK Points": "FL",
        "Averaged DK Points": "ETR/FL Averaged",
    }
    messages: List[str] = []
    required_players = list(required_players or [])
    ignored_players = list(ignored_players or [])
    ignored_set = {name for name in ignored_players if name}
    computed_conflicts = [name for name in required_players if name in ignored_set]
    filtered_required_players = [
        name for name in required_players if name not in ignored_set
    ]
    final_conflicts = list(dict.fromkeys((constraint_conflicts or []) + computed_conflicts))
    data_age = (
        f"ETR {_format_relative_age(etr_last_updated, now)} | "
        f"FL {_format_relative_age(flabs_last_updated, now)}"
    )

    for change in changes:
        metric = change["metric"]
        same_as_etr = bool(change.get("same_as_etr")) and metric == "Averaged DK Points"
        added = change["added"]
        removed = change["removed"]
        new_lineup = change.get("new_lineup", [])
        old_lineup = change.get("old_lineup", [])

        deltas_dict = update_and_get_player_deltas(new_lineup, metric)

        total_points = sum(player[metric] for player in new_lineup)
        total_salary = sum(player["Salary"] for player in new_lineup)
        delta_points = 0.0
        if old_lineup:
            old_total_points = sum(player[metric] for player in old_lineup)
            delta_points = total_points - old_total_points

        display_name = metric_display_map.get(metric, metric)
        conflict_names = [_short_name(name) for name in final_conflicts if name]
        if same_as_etr:
            lines = [
                f"🚨 {display_name} Opto changed ({data_age})",
                "Note: ETR/FL averaged lineup is the same as ETR (players + salary).",
            ]
        else:
            lines = [
                f"🚨 {display_name} Opto changed ({data_age})",
            ]
            if conflict_names:
                lines.append(
                    f"Note: ignored overrides required for {', '.join(conflict_names)}."
                )
            lines.extend(
                [
                f"Total: {total_points:.1f} pts (Δ {delta_points:+.1f}) | ${total_salary:,}",
                "",
                ]
            )

        if not same_as_etr:
            old_positions = {
                p.get("Name"): p.get("Position") for p in old_lineup if p.get("Name")
            }
            new_positions = {
                p.get("Name"): p.get("Position") for p in new_lineup if p.get("Name")
            }
            move_names = [
                name
                for name in new_positions
                if name in old_positions and new_positions[name] != old_positions[name]
            ]
            move_names_set = set(move_names)
            if move_names_set:
                added = [p for p in added if p.get("Name") not in move_names_set]
                removed = [p for p in removed if p.get("Name") not in move_names_set]

            grouped_changes: Dict[str, Dict[str, List[Dict]]] = {}
            for player in added:
                position = player["Position"]
                grouped_changes.setdefault(position, {"added": [], "removed": []})
                grouped_changes[position]["added"].append(player)
            for player in removed:
                position = player["Position"]
                grouped_changes.setdefault(position, {"added": [], "removed": []})
                grouped_changes[position]["removed"].append(player)

            changes_rows = []
            if grouped_changes:
                sorted_positions = sorted(
                    grouped_changes.keys(), key=position_order.index
                )
                for position in sorted_positions:
                    added_players = grouped_changes[position]["added"]
                    removed_players = grouped_changes[position]["removed"]
                    row_count = max(len(added_players), len(removed_players))
                    for idx in range(row_count):
                        added_player = (
                            added_players[idx] if idx < len(added_players) else None
                        )
                        removed_player = (
                            removed_players[idx] if idx < len(removed_players) else None
                        )
                        if not added_player and not removed_player:
                            continue
                        added_text = ""
                        removed_text = ""
                        if added_player:
                            delta = deltas_dict.get(
                                added_player["Name"], PlayerDeltas()
                            )
                            emoji, value = _parse_delta(delta.points)
                            delta_display = _format_delta_value(emoji, value)
                            if delta_display:
                                added_text = (
                                    f"➕ {_short_name(added_player['Name'])} "
                                    f"({added_player[metric]:.1f} {delta_display})"
                                )
                            else:
                                added_text = (
                                    f"➕ {_short_name(added_player['Name'])} "
                                    f"({added_player[metric]:.1f})"
                                )
                        if removed_player:
                            removed_text = f"➖ {_short_name(removed_player['Name'])}"
                        changes_rows.append(
                            (_short_position(position), added_text, removed_text)
                        )

            if changes_rows:
                lines.append("Changes:")
                pos_width = max(_display_width(p) for p, _, _ in changes_rows)
                added_width = max(_display_width(a) for _, a, _ in changes_rows)
                formatted_changes = []
                for pos, added_text, removed_text in changes_rows:
                    formatted_changes.append(
                        f"{_pad_display(pos, pos_width)} "
                        f"{_pad_display(added_text, added_width)} "
                        f"{removed_text}".rstrip()
                    )
                lines.extend(["```text"] + formatted_changes + ["```"])

            if move_names:
                lines.append("Moves:")
                lines.append("```text")
                for name in move_names:
                    old_pos = _short_position(old_positions.get(name, ""))
                    new_pos = _short_position(new_positions.get(name, ""))
                    lines.append(f"🔁 {_short_name(name)}: {old_pos} → {new_pos}")
                lines.append("```")

        if not same_as_etr:
            lines.append("Full lineup:")
            lines.append("```text")
            lines.extend(
                _build_lineup_table(new_lineup, deltas_dict, metric, position_order)
            )
            lines.append("```")

        if filtered_required_players and not same_as_etr:
            lines.append("Required players:")
            required_rows = []
            for player in filtered_required_players:
                display_name = _short_name(player)
                team = ""
                for entry in new_lineup:
                    if entry.get("Name") == player:
                        team = _team_initials(entry.get("Team"))
                        break
                required_rows.append((display_name, team))
            if required_rows:
                name_width = max(_display_width(n) for n, _ in required_rows)
                lines.append("```text")
                for name, team in required_rows:
                    lines.append(f"{_pad_display(name, name_width)}  {team}".rstrip())
                lines.append("```")

        if ignored_players and not same_as_etr:
            lines.append("Ignored players:")
            in_lineup_rows = []
            other_rows = []
            for player in ignored_players:
                display_name = _short_name(player)
                team = ""
                for entry in new_lineup:
                    if entry.get("Name") == player:
                        team = _team_initials(entry.get("Team"))
                        break
                row = (display_name, team)
                if team:
                    in_lineup_rows.append(row)
                else:
                    other_rows.append(row)
            ignored_rows = in_lineup_rows + other_rows
            if ignored_rows:
                name_width = max(_display_width(n) for n, _ in ignored_rows)
                lines.append("```text")
                for name, team in ignored_rows:
                    lines.append(f"{_pad_display(name, name_width)}  {team}".rstrip())
                lines.append("```")

        messages.append("\n".join(lines))

    return messages
