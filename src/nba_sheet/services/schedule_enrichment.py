from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from zoneinfo import ZoneInfo

from nba_sheet.services.types import ScheduleEnrichableTable


def enrich_records_with_schedule(
    records: ScheduleEnrichableTable,
    team_tipoffs: Mapping[str, datetime],
    team_matchups: Mapping[str, str],
) -> None:
    """
    Mutate projection records with schedule fields:
    Game, Tipoff (ET), TipoffUtc, TipoffSortKey.
    """
    eastern = ZoneInfo("America/New_York")

    def _fmt_et(dt_utc: datetime | None) -> str:
        if dt_utc is None:
            return ""
        return dt_utc.astimezone(eastern).strftime("%Y-%m-%d %H:%M")

    for rec in records.values():
        team = rec.get("Team")
        tm = team.upper() if isinstance(team, str) else ""
        tip = team_tipoffs.get(tm)
        rec["Game"] = team_matchups.get(tm, "")
        rec["Tipoff (ET)"] = _fmt_et(tip) if tip else ""
        rec["TipoffUtc"] = tip.isoformat().replace("+00:00", "Z") if tip else ""
        rec["TipoffSortKey"] = str(int(tip.timestamp())) if tip else ""
