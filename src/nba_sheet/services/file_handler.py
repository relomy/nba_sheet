import json
import os
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional


def file_exists(filename: str) -> bool:
    """Return True if the file exists on disk."""
    return os.path.isfile(filename)


def save_to_file(filename: str, content: str) -> None:
    """Write text content to a file."""
    with open(filename, "w", encoding="utf-8") as outfile:
        outfile.write(content)


def load_from_file(filename: str) -> str:
    """Read and return text content from a file."""
    with open(filename, "r", encoding="utf-8") as infile:
        return infile.read()


def read_last_updated(
    file_path: str, read_text: Optional[Callable[[str], str]] = None
) -> dict[str, Optional[datetime] | Optional[str]]:
    """Read the last updated timestamps from a JSON file."""
    try:
        if read_text:
            raw = read_text(file_path)
            data = json.loads(raw)
        else:
            with open(file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
        if "last_updated" in data:
            return {
                "etr_last_updated": datetime.fromisoformat(data.get("last_updated")),
                "flabs_last_updated": None,
                "required_players_signature": None,
                "ignored_players_signature": None,
            }
        return {
            "etr_last_updated": _parse_dt(data.get("etr_last_updated")),
            "flabs_last_updated": _parse_dt(data.get("flabs_last_updated")),
            "required_players_signature": data.get("required_players_signature"),
            "ignored_players_signature": data.get("ignored_players_signature"),
        }
    except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError, TypeError):
        return {
            "etr_last_updated": None,
            "flabs_last_updated": None,
            "required_players_signature": None,
            "ignored_players_signature": None,
        }


def write_last_updated(
    file_path: str,
    etr_last_updated: Optional[datetime],
    flabs_last_updated: Optional[datetime],
    required_players_signature: Optional[str] = None,
    ignored_players_signature: Optional[str] = None,
    write_text: Optional[Callable[[str, str], None]] = None,
) -> None:
    """Write the last updated timestamps to a JSON file."""
    payload = json.dumps(
        {
            "etr_last_updated": _format_dt(etr_last_updated),
            "flabs_last_updated": _format_dt(flabs_last_updated),
            "required_players_signature": required_players_signature,
            "ignored_players_signature": ignored_players_signature,
        }
    )
    if write_text:
        write_text(file_path, payload)
        return
    atomic_write_text(file_path, payload)


def atomic_write_text(path: str | Path, contents: str) -> None:
    target = Path(path)
    tmp_path = target.with_name(target.name + ".tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as file:
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except BaseException:
            pass
        raise


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _format_dt(value: Optional[datetime]) -> Optional[str]:
    if not value:
        return None
    return value.isoformat()
