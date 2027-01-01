import contextlib
import json
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import cast


def file_exists(filename: str) -> bool:
    """Return True if the file exists on disk."""
    return os.path.isfile(filename)


def save_to_file(filename: str, content: str) -> None:
    """Write text content to a file."""
    with open(filename, "w", encoding="utf-8") as outfile:
        outfile.write(content)


def load_from_file(filename: str) -> str:
    """Read and return text content from a file."""
    with open(filename, encoding="utf-8") as infile:
        return infile.read()


def constraints_signature(required_players_signature: str | None, ignored_players_signature: str | None) -> str:
    """One value for the locked and ignored players together."""
    return f"{required_players_signature or ''}\n{ignored_players_signature or ''}"


def read_last_updated(
    file_path: str, read_text: Callable[[str], str] | None = None
) -> dict[str, datetime | None | str]:
    """Read the last updated timestamps and player constraints from a JSON file.

    The ``*_players_signature`` values are the constraints a run last saw. ``etr_constraints_signature`` is the
    constraints of the last ETR lineup solved, and ``etr_unsolved_signature`` those an ETR solve last found no
    lineup for. A file without the first counts what was seen as solved.
    """
    try:
        if read_text:
            raw = read_text(file_path)
            data = json.loads(raw)
        else:
            with open(file_path, encoding="utf-8") as file:
                data = json.load(file)
        if "last_updated" in data:
            return {
                "etr_last_updated": datetime.fromisoformat(data.get("last_updated")),
                "flabs_last_updated": None,
                "required_players_signature": None,
                "ignored_players_signature": None,
                "etr_constraints_signature": constraints_signature(None, None),
                "etr_unsolved_signature": None,
            }
        seen = constraints_signature(data.get("required_players_signature"), data.get("ignored_players_signature"))
        return {
            "etr_last_updated": _parse_dt(data.get("etr_last_updated")),
            "flabs_last_updated": _parse_dt(data.get("flabs_last_updated")),
            "required_players_signature": data.get("required_players_signature"),
            "ignored_players_signature": data.get("ignored_players_signature"),
            "etr_constraints_signature": data.get("etr_constraints_signature", seen),
            "etr_unsolved_signature": data.get("etr_unsolved_signature"),
        }
    except (FileNotFoundError, json.JSONDecodeError, KeyError, ValueError, TypeError):
        return {
            "etr_last_updated": None,
            "flabs_last_updated": None,
            "required_players_signature": None,
            "ignored_players_signature": None,
            "etr_constraints_signature": constraints_signature(None, None),
            "etr_unsolved_signature": None,
        }


def write_last_updated(
    file_path: str,
    etr_last_updated: datetime | None,
    flabs_last_updated: datetime | None,
    required_players_signature: str | None = None,
    ignored_players_signature: str | None = None,
    write_text: Callable[[str, str], None] | None = None,
    *,
    etr_lineup_solved: bool | None = None,
) -> None:
    """Write the last updated timestamps and player constraints to a JSON file.

    ``etr_lineup_solved`` says whether this run's ETR solve with these constraints found a lineup. With
    ``None`` the run solved none, and what the file says about ETR's constraints is kept. It is read here,
    not at the run's start: another run may have solved the change since then.
    """
    signature = constraints_signature(required_players_signature, ignored_players_signature)
    solved, unsolved = _etr_constraints(file_path, signature, etr_lineup_solved)
    payload = json.dumps(
        {
            "etr_last_updated": _format_dt(etr_last_updated),
            "flabs_last_updated": _format_dt(flabs_last_updated),
            "required_players_signature": required_players_signature,
            "ignored_players_signature": ignored_players_signature,
            "etr_constraints_signature": solved,
            "etr_unsolved_signature": unsolved,
        }
    )
    if write_text:
        write_text(file_path, payload)
        return
    atomic_write_text(file_path, payload)


def _etr_constraints(file_path: str, signature: str, etr_lineup_solved: bool | None) -> tuple[str | None, str | None]:
    """What to save as the constraints ETR's lineup was solved with, and as those that gave no lineup."""
    if etr_lineup_solved:
        return signature, None
    previous = read_last_updated(file_path)
    solved = cast("str | None", previous["etr_constraints_signature"])
    if etr_lineup_solved is None:
        return solved, cast("str | None", previous["etr_unsolved_signature"])
    # No lineup for other players than last solved: no saved lineup is current, even for those if reverted to.
    return solved if solved == signature else None, signature


def atomic_write_text(path: str | Path, contents: str, *, tmp_suffix: str = ".tmp") -> None:
    target = Path(path)
    tmp_path = target.with_name(target.name + tmp_suffix)
    try:
        with open(tmp_path, "w", encoding="utf-8") as file:
            file.write(contents)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp_path, target)
    except BaseException:
        with contextlib.suppress(OSError):  # best-effort cleanup; the original error is re-raised
            tmp_path.unlink(missing_ok=True)
        raise


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _format_dt(value: datetime | None) -> str | None:
    if not value:
        return None
    return value.isoformat()
