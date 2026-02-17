import json
from datetime import datetime, timezone

from nba_sheet.services.file_handler import (
    _format_dt,
    _parse_dt,
    file_exists,
    load_from_file,
    read_last_updated,
    save_to_file,
    write_last_updated,
)


def test_read_last_updated_legacy_key(tmp_path) -> None:
    path = tmp_path / "last_updated.json"
    stamp = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc).isoformat()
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
    }


def test_write_last_updated_round_trip(tmp_path) -> None:
    path = tmp_path / "last_updated.json"
    etr = datetime(2026, 1, 2, 7, 30, tzinfo=timezone.utc)
    flabs = datetime(2026, 1, 2, 8, 30, tzinfo=timezone.utc)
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


def test_write_last_updated_uses_injected_writer() -> None:
    calls = []

    def fake_write(path, contents):
        calls.append((path, contents))

    etr = datetime(2026, 1, 2, 7, 30, tzinfo=timezone.utc)
    flabs = datetime(2026, 1, 2, 8, 30, tzinfo=timezone.utc)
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
