"""Synthetic ETR-shaped inputs for browser snapshot builder tests."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeAlias, cast

from nba_sheet.services.types import LineupEntry, LineupResult, ProjectionRecord, ProjectionTable

UTC = timezone.utc
ETR_UPDATED_AT = datetime(2026, 12, 4, 19, 5, tzinfo=UTC)
CAPTURED_AT = datetime(2026, 12, 4, 19, 7, 30, tzinfo=UTC)
TIPOFFS = {
    "ATL": datetime(2026, 12, 4, 23, 0, tzinfo=UTC),
    "BOS": datetime(2026, 12, 5, 0, 0, tzinfo=UTC),
    "CHI": datetime(2026, 12, 5, 0, 30, tzinfo=UTC),
    "DAL": datetime(2026, 12, 5, 1, 0, tzinfo=UTC),
    "DEN": datetime(2026, 12, 5, 2, 0, tzinfo=UTC),
}

# (name, team, DK Position, YPosition, DK Salary, DK Points, Minutes, Opto slot)
Row: TypeAlias = tuple[str, str, str, str, str, float, float, str | None]
SMALL_POOL: list[Row] = [
    ("Ava Point", "ATL", "PG", "PG", "9000", 45.0, 34.0, "PG"),
    ("Ben Shooter", "BOS", "SG", "", "7000", 35.0, 32.0, "SG"),
    ("Cal Wing", "CHI", "SF", "SF", "6000", 30.0, 30.0, "SF"),
    ("Dan Forward", "DAL", "PF/C", "PF/C", "5000", 25.0, 28.0, "PF"),
    ("Élie Centré", "DEN", "C", "C", "6000", 28.0, 29.0, "C"),
    ("Finn Guard", "ATL", "PG/SG", "PG/SG", "5500", 26.0, 27.0, "G"),
    ("Gus Flex", "BOS", "SF", "SF/PF", "5500", 24.5, 26.0, "F"),
    ("Hal Util", "CHI", "C", "C", "4000", 20.0, 0.0, "UTIL"),
    ("Ike Bench", "DEN", "PG", "PG", "0", 12.0, 10.0, None),
]


def etr_record(
    name: str,
    team: str,
    dk_pos: str,
    y_pos: str,
    salary: str,
    points: float,
    minutes: float,
    slate_id: str = "",
    site: str = "DK",
):
    return cast(
        ProjectionRecord,
        {
            "Name": name,
            "Team": team,
            "Position": dk_pos,
            "DK Position": dk_pos,
            "YPosition": y_pos,
            "DK Salary": salary,
            "DK Points": points,
            "Minutes": minutes,
            "site": site,
            "slateId": slate_id,
        },
    )


def etr_table(rows: list[Row] = SMALL_POOL) -> ProjectionTable:
    return {
        name: etr_record(name, team, dk_pos, y_pos, salary, points, minutes)
        for name, team, dk_pos, y_pos, salary, points, minutes, _slot in rows
    }


def etr_opto(rows: list[Row] = SMALL_POOL) -> LineupResult:
    entries: list[dict[str, Any]] = [
        {
            "Name": name,
            "Position": slot,
            "Team": team,
            "Salary": int(salary),
            "ETR DK Points": points,
            "Minutes": minutes,
            "Eligible": y_pos or dk_pos,
        }
        for name, team, dk_pos, y_pos, salary, points, minutes, slot in rows
        if slot is not None
    ]
    return cast(
        LineupResult,
        {
            "Lineup": cast(list[LineupEntry], entries),
            "Total ETR DK Points": sum(entry["ETR DK Points"] for entry in entries),
            "Total Salary": sum(entry["Salary"] for entry in entries),
        },
    )


def fixed_clock() -> datetime:
    return CAPTURED_AT


ROOT = Path(__file__).parents[1]
GOLDEN_SNAPSHOT_PATH = ROOT / "web" / "fixtures" / "etr-golden-snapshot.json"
# The synthetic slate's known optimum (web/src/snapshot.test.ts), with late-swap slots.
GOLDEN_OPTO_SLOTS = {
    "Austin Reaves": "PG",
    "Cam Thomas": "SG",
    "OG Anunoby": "SF",
    "Naz Reid": "PF",
    "Daniel Gafford": "C",
    "Coby White": "G",
    "Jabari Smith Jr.": "F",
    "Walker Kessler": "UTIL",
}


def golden_rows() -> list[Row]:
    """ETR-shaped rows from the synthetic browser slate, plus one zero-salary row the snapshot must drop."""
    slate = json.loads((ROOT / "web" / "fixtures" / "synthetic-slate.json").read_text())
    rows: list[Row] = []
    for p in slate:
        positions = "/".join(p["positions"])
        row = (p["name"], p["team"], positions, positions, str(p["salary"]), p["projection"], float(p["minutes"]))
        rows.append((*row, GOLDEN_OPTO_SLOTS.get(p["name"])))
    rows.append(("Zero Salary Reserve", "DEN", "PG", "PG", "0", 5.0, 8.0, None))
    return rows


def golden_tipoffs() -> dict[str, datetime]:
    tipoffs = {team: datetime(2026, 12, 5, 0, 0, tzinfo=UTC) for _name, team, *_rest in golden_rows()}
    tipoffs["BOS"] = datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    return tipoffs


def golden_etr_table() -> ProjectionTable:
    return {
        name: etr_record(name, team, dk_pos, y_pos, salary, points, minutes, slate_id=str(10_000_000 + index))
        for index, (name, team, dk_pos, y_pos, salary, points, minutes, _slot) in enumerate(golden_rows(), start=1)
    }
