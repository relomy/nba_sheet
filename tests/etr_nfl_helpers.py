"""Shared ETR NFL test constants and builders."""

import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 19, 10, tzinfo=ZoneInfo("America/New_York"))
SHOWDOWN_NOW = datetime(2026, 12, 17, 19, 32, tzinfo=ZoneInfo("America/New_York"))
HTML = (FIXTURES / "etr_nfl_main.html").read_text(encoding="utf-8")
SHOWDOWN_HTML = (FIXTURES / "etr_nfl_showdown.html").read_text(encoding="utf-8")


def showdown_rows(html: str = SHOWDOWN_HTML) -> list[dict]:
    """Decode the embedded Showdown dataset rows from a fixture page."""
    match = re.search(r'JSON\.parse\(("(?:\\.|[^"\\])*")\)', html)
    assert match is not None
    return json.loads(json.loads(match[1]))["rows"]


def showdown_html(rows: list[dict]) -> str:
    """Build a Showdown page embedding exactly these dataset rows."""
    payload = json.dumps(json.dumps({"rows": rows}))
    return f"<script>const PROJECTION_DATASET_7 = JSON.parse({payload});</script>"


def mini_row(player: str, team: str, opponent: str, **fields) -> dict:
    """One invented row of an Early Only / Saturday list."""
    return {
        "player": player,
        "position": "WR",
        "team": team,
        "opponent": opponent,
        "salary": 5000,
        "projection": 10.5,
        "ownership": 7.5,
        "ceiling": 20,
        "playerId": 1,
    } | fields


def mini_list(title: str, rows: list[dict], *, dataset_id: int, updated: str = "2026-12-26T18:48:05+00:00") -> str:
    """One list's div and its dataset script, as the Early Only / Afternoon Only page carries them."""
    payload = json.dumps(json.dumps({"rows": rows}))
    return (
        f"<div class='dk-early-late-weekly-projections' data-id='{dataset_id}' data-title='{title}' "
        f"data-updated-at='{updated}'></div><script>window.PROJECTION_DATASET_{dataset_id} = JSON.parse({payload});</script>"
    )
