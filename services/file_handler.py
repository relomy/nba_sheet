import json
import os
from datetime import datetime
from typing import Optional


def file_exists(filename):
    return os.path.isfile(filename)


def save_to_file(filename, content):
    with open(filename, "w", encoding="utf-8") as outfile:
        outfile.write(content)


def load_from_file(filename):
    with open(filename, "r", encoding="utf-8") as infile:
        return infile.read()


def read_last_updated(file_path: str) -> dict[str, Optional[datetime]]:
    """Read the last updated timestamps from a JSON file."""
    try:
        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)
        if "last_updated" in data:
            return {
                "etr_last_updated": datetime.fromisoformat(data.get("last_updated")),
                "flabs_last_updated": None,
            }
        return {
            "etr_last_updated": _parse_dt(data.get("etr_last_updated")),
            "flabs_last_updated": _parse_dt(data.get("flabs_last_updated")),
        }
    except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError, TypeError):
        return {"etr_last_updated": None, "flabs_last_updated": None}


def write_last_updated(
    file_path: str,
    etr_last_updated: Optional[datetime],
    flabs_last_updated: Optional[datetime],
) -> None:
    """Write the last updated timestamps to a JSON file."""
    with open(file_path, "w", encoding="utf-8") as file:
        json.dump(
            {
                "etr_last_updated": _format_dt(etr_last_updated),
                "flabs_last_updated": _format_dt(flabs_last_updated),
            },
            file,
        )


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _format_dt(value: Optional[datetime]) -> Optional[str]:
    if not value:
        return None
    return value.isoformat()
