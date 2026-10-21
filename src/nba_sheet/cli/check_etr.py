"""Check ETR authentication and parsing without updating sheets or saved state."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv

from nba_sheet.config import load_config
from nba_sheet.services.implementations.etr.parser import EtrParser
from nba_sheet.services.implementations.etr_service import EtrService
from nba_sheet.services.projections.normalize import get_metric_float, get_position, get_salary_int, get_team
from nba_sheet.services.providers.etr_provider import ETR_PROJECTIONS_URL, EtrProvider
from nba_sheet.services.types import ProjectionRecord


def _usable_projection(record: ProjectionRecord) -> bool:
    points = get_metric_float(record, "DK Points")
    positions = set(get_position(record).split("/"))
    return (
        bool(get_team(record))
        and positions <= {"PG", "SG", "SF", "PF", "C"}
        and get_salary_int(record) > 0
        and math.isfinite(points)
        and points > 0
    )


def main() -> int:
    load_dotenv()
    config = load_config()
    service = EtrService(config["etr_username"], config["etr_password"])
    url = ETR_PROJECTIONS_URL
    result: dict[str, object] = {"url": url, "authenticated": False}
    with TemporaryDirectory(prefix="nba-sheet-etr-check-") as directory:
        service.COOKIE_FILE = str(Path(directory) / "cookies.pkl")
        service.login()
        result["authenticated"] = service.is_logged_in
        if service.is_logged_in:
            response = service.get(url)
            result["status"] = response.status_code
            result["content_type"] = response.headers.get("Content-Type", "").split(";", 1)[0]
            parser = EtrParser()
            projections = EtrProvider(service).fetch(response.text, include_all=False)
            result["projection_rows"] = len(projections.records)
            result["usable_rows"] = sum(_usable_projection(record) for record in projections.records.values())
            updated = parser.parse_projections_last_updated(response.text)
            result["updated_at"] = updated.isoformat() if updated else None
    print(json.dumps(result, sort_keys=True))
    return 0 if result.get("status") == 200 and result.get("usable_rows", 0) else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    raise SystemExit(main())
