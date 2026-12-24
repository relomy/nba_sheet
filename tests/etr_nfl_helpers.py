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
