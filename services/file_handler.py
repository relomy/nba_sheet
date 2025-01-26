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


def read_last_updated(file_path: str) -> Optional[datetime]:
    """Read the last updated timestamp from a JSON file."""
    try:
        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)
        return datetime.fromisoformat(data.get("last_updated"))
    except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError):
        return None


def write_last_updated(file_path: str, last_updated: datetime) -> None:
    """Write the last updated timestamp to a JSON file."""
    with open(file_path, "w", encoding="utf-8") as file:
        json.dump({"last_updated": last_updated.isoformat()}, file)
