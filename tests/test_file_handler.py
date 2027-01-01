import errno
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from nba_sheet.services import file_handler
from nba_sheet.services.file_handler import (
    _format_dt,
    _parse_dt,
    atomic_write_text,
    file_exists,
    load_from_file,
    read_last_updated,
    save_to_file,
    write_last_updated,
)


def test_read_last_updated_legacy_key(tmp_path) -> None:
    path = tmp_path / "last_updated.json"
    stamp = datetime(2026, 1, 1, 12, 0, tzinfo=UTC).isoformat()
    with open(path, "w", encoding="utf-8") as file:
        json.dump({"last_updated": stamp}, file)

    result = read_last_updated(str(path))
    assert result["etr_last_updated"] == datetime.fromisoformat(stamp)
    assert result["flabs_last_updated"] is None
    assert result["required_players_signature"] is None
    assert result["ignored_players_signature"] is None


def test_read_last_updated_invalid_json(tmp_path) -> None:
    path = tmp_path / "last_updated.json"
    path.write_text("{bad json", encoding="utf-8")
    result = read_last_updated(str(path))
    assert result == {
        "etr_last_updated": None,
        "flabs_last_updated": None,
        "required_players_signature": None,
        "ignored_players_signature": None,
        "etr_constraints_signature": "\n",
        "etr_unsolved_signature": None,
    }


def test_read_last_updated_missing_file_via_injected_reader() -> None:
    def fake_read(_path):
        raise FileNotFoundError("missing")

    result = read_last_updated("missing.json", read_text=fake_read)
    assert result == {
        "etr_last_updated": None,
        "flabs_last_updated": None,
        "required_players_signature": None,
        "ignored_players_signature": None,
        "etr_constraints_signature": "\n",
        "etr_unsolved_signature": None,
    }


def test_write_last_updated_round_trip(tmp_path) -> None:
    path = tmp_path / "last_updated.json"
    etr = datetime(2026, 1, 2, 7, 30, tzinfo=UTC)
    flabs = datetime(2026, 1, 2, 8, 30, tzinfo=UTC)
    write_last_updated(
        str(path),
        etr_last_updated=etr,
        flabs_last_updated=flabs,
        required_players_signature="req:v1",
        ignored_players_signature="ign:v1",
    )

    result = read_last_updated(str(path))
    assert result["etr_last_updated"] == etr
    assert result["flabs_last_updated"] == flabs
    assert result["required_players_signature"] == "req:v1"
    assert result["ignored_players_signature"] == "ign:v1"
    assert not (tmp_path / "last_updated.json.tmp").exists()


def test_a_file_saved_before_etr_constraints_were_kept_counts_what_was_seen_as_solved(tmp_path) -> None:
    path = tmp_path / "last_updated.json"
    old = {
        "etr_last_updated": "2026-01-02T07:30:00+00:00",
        "flabs_last_updated": None,
        "required_players_signature": "Req",
        "ignored_players_signature": "Skip",
    }
    path.write_text(json.dumps(old), encoding="utf-8")

    result = read_last_updated(str(path))

    assert result["etr_constraints_signature"] == "Req\nSkip"
    assert result["etr_unsolved_signature"] is None


@pytest.mark.parametrize(
    ("solved", "etr_solved", "etr_unsolved"),
    [
        (True, "New\n", None),
        (False, None, "New\n"),
        (None, None, "Tried\n"),
    ],
)
def test_etr_constraints_move_on_only_with_an_etr_lineup(tmp_path, solved, etr_solved, etr_unsolved) -> None:
    path = str(tmp_path / "last_updated.json")
    write_last_updated(path, None, None, "Old", "", etr_lineup_solved=True)
    write_last_updated(path, None, None, "Tried", "", etr_lineup_solved=False)

    write_last_updated(path, None, None, "New", "", etr_lineup_solved=solved)

    result = read_last_updated(path)
    assert result["required_players_signature"] == "New"
    assert result["etr_constraints_signature"] == etr_solved
    assert result["etr_unsolved_signature"] == etr_unsolved


def test_a_solve_with_no_lineup_for_the_players_already_solved_leaves_nothing_pending(tmp_path) -> None:
    path = str(tmp_path / "last_updated.json")
    write_last_updated(path, None, None, "Old", "", etr_lineup_solved=True)

    write_last_updated(path, None, None, "Old", "", etr_lineup_solved=False)

    assert read_last_updated(path)["etr_constraints_signature"] == "Old\n"


def test_write_last_updated_uses_injected_writer() -> None:
    calls = []

    def fake_write(path, contents):
        calls.append((path, contents))

    etr = datetime(2026, 1, 2, 7, 30, tzinfo=UTC)
    flabs = datetime(2026, 1, 2, 8, 30, tzinfo=UTC)
    write_last_updated(
        "last_updated.json",
        etr_last_updated=etr,
        flabs_last_updated=flabs,
        required_players_signature="req:v1",
        ignored_players_signature="ign:v1",
        write_text=fake_write,
    )

    assert len(calls) == 1
    path, contents = calls[0]
    assert path == "last_updated.json"
    data = json.loads(contents)
    assert data["etr_last_updated"] == etr.isoformat()
    assert data["flabs_last_updated"] == flabs.isoformat()
    assert data["required_players_signature"] == "req:v1"
    assert data["ignored_players_signature"] == "ign:v1"


def test_atomic_write_text_removes_temp_after_fsync_failure(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    path.write_text("previous state", encoding="utf-8")

    def fail_fsync(_fd: int) -> None:
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(file_handler.os, "fsync", fail_fsync)

    with pytest.raises(OSError, match="disk full"):
        atomic_write_text(path, "next state")

    assert path.read_text(encoding="utf-8") == "previous state"
    assert not (tmp_path / "state.json.tmp").exists()


def test_atomic_write_text_preserves_fsync_error_when_cleanup_fails(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    original_error = OSError(errno.ENOSPC, "disk full")

    def fail_fsync(_fd: int) -> None:
        raise original_error

    def fail_unlink(_path: Path, *, missing_ok: bool = False) -> None:
        raise PermissionError("cleanup denied")

    monkeypatch.setattr(file_handler.os, "fsync", fail_fsync)
    monkeypatch.setattr(Path, "unlink", fail_unlink)

    with pytest.raises(OSError) as exc_info:
        atomic_write_text(path, "next state")

    assert exc_info.value is original_error


def test_atomic_write_text_removes_temp_after_replace_failure(tmp_path, monkeypatch) -> None:
    path = tmp_path / "state.json"
    path.write_text("previous state", encoding="utf-8")

    def fail_replace(_source: Path, _target: Path) -> None:
        raise OSError("replace failed")

    monkeypatch.setattr(file_handler.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        atomic_write_text(path, "next state")

    assert path.read_text(encoding="utf-8") == "previous state"
    assert not (tmp_path / "state.json.tmp").exists()


def test_file_helpers_round_trip(tmp_path) -> None:
    path = tmp_path / "sample.txt"
    assert not file_exists(str(path))
    save_to_file(str(path), "hello")
    assert file_exists(str(path))
    assert load_from_file(str(path)) == "hello"


def test_parse_and_format_dt_helpers() -> None:
    stamp = "2026-01-02T03:04:05+00:00"
    parsed = _parse_dt(stamp)
    assert parsed == datetime.fromisoformat(stamp)
    assert _parse_dt(None) is None
    assert _format_dt(parsed) == stamp
    assert _format_dt(None) is None
