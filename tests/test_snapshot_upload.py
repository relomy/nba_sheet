import logging
import sys
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from nba_sheet import config
from nba_sheet.cli import snapshot_upload
from nba_sheet.services.nfl_saved import save_nfl_rows
from tests.snapshot_upload_helpers import SETTINGS, FakeClient, no_schedule

pytestmark = pytest.mark.usefixtures("hermetic_entry_point")

# Not what a JSON round trip would produce, so re-serialising it fails the byte comparison.
SNAPSHOT_BYTES = b'{ "snapshotId": "s1",\n  "players": ["Jokic\\u0107", "Don\xc4\x8di\xc4\x87"] }\n'


@pytest.fixture
def snapshot_file(monkeypatch, tmp_path):
    path = tmp_path / "snapshot.json"
    path.write_bytes(SNAPSHOT_BYTES)
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(path))
    return path


def test_every_run_puts_the_snapshot_bytes_to_the_fixed_key(snapshot_file):
    client = FakeClient()

    snapshot_upload.run_cli([], make_client=lambda settings: client, load_schedule=no_schedule)
    snapshot_upload.run_cli([], make_client=lambda settings: client, load_schedule=no_schedule)

    expected = {
        "Bucket": "test-bucket",
        "Key": "browser_snapshot.json",
        "Body": SNAPSHOT_BYTES,
        "ContentType": "application/json",
    }
    assert client.puts == [expected, expected]


def test_every_run_uploads_the_etr_status_after_the_data_even_when_nothing_changed(snapshot_file):
    config.etr_status_path().write_bytes(b'{"version": 1, "sources": {}}\n')
    client = FakeClient()

    for _ in range(2):
        snapshot_upload.run_cli([], make_client=lambda settings: client, load_schedule=no_schedule)

    assert [put["Key"] for put in client.puts] == ["browser_snapshot.json", "etr_status.json"] * 2
    assert client.puts[-1]["Body"] == config.etr_status_path().read_bytes()


def test_a_missing_etr_status_is_logged_and_the_snapshot_still_uploads(snapshot_file, caplog):
    caplog.set_level(logging.INFO)
    client = FakeClient()

    snapshot_upload.run_cli([], make_client=lambda settings: client, load_schedule=no_schedule)

    assert [put["Key"] for put in client.puts] == ["browser_snapshot.json"]
    assert f"ETR_STATUS_UPLOAD_SKIPPED reason=file_missing path={config.etr_status_path()}" in caplog.messages


def test_the_etr_status_is_read_before_the_files_are_built_so_it_is_never_newer_than_them(snapshot_file):
    config.etr_status_path().write_bytes(b"before the build")
    save_nfl_rows(config.nfl_saved_path("Main"), "Main", datetime(2026, 12, 18, tzinfo=UTC), [{"player": "x"}])
    client = FakeClient()

    def build_nfl_while_the_pipeline_saves(_saved):
        config.etr_status_path().write_bytes(b"saved during the build")
        return "{}\n"

    snapshot_upload.run_cli(
        [], make_client=lambda settings: client, build_nfl=build_nfl_while_the_pipeline_saves, load_schedule=no_schedule
    )

    assert [(put["Key"], put["Body"]) for put in client.puts] == [
        ("browser_snapshot.json", SNAPSHOT_BYTES),
        ("nfl_main.json", b"{}\n"),
        ("etr_status.json", b"before the build"),
    ]


def test_an_unreadable_etr_status_fails_the_run_after_the_other_files_upload(snapshot_file, caplog):
    config.etr_status_path().mkdir()
    client = FakeClient()

    with pytest.raises(IsADirectoryError):
        snapshot_upload.run_cli([], make_client=lambda settings: client, load_schedule=no_schedule)

    assert [put["Key"] for put in client.puts] == ["browser_snapshot.json"]
    assert f"ETR_STATUS_READ_FAILED path={config.etr_status_path()}" in caplog.messages


def upload_messages(caplog):
    return [m for m in caplog.messages if m.startswith("SNAPSHOT_UPLOAD")]


def unexpected_client(settings):
    raise AssertionError("Uploader built a client when it had nothing to do")


def test_missing_snapshot_does_nothing_and_says_why(monkeypatch, tmp_path, caplog):
    missing = tmp_path / "absent.json"
    monkeypatch.setenv("NBA_SHEET_BROWSER_SNAPSHOT_FILE", str(missing))
    caplog.set_level(logging.INFO)

    snapshot_upload.run_cli([], make_client=unexpected_client, load_schedule=no_schedule)

    assert upload_messages(caplog) == [f"SNAPSHOT_UPLOAD_SKIPPED reason=snapshot_missing path={missing}"]


@pytest.mark.parametrize("value", [None, "", "   "], ids=["unset", "empty", "blank"])
@pytest.mark.parametrize("name", list(SETTINGS))
def test_unset_or_blank_setting_does_nothing_and_names_it(monkeypatch, snapshot_file, caplog, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    caplog.set_level(logging.INFO)

    snapshot_upload.run_cli([], make_client=unexpected_client, load_schedule=no_schedule)

    assert upload_messages(caplog) == [f"SNAPSHOT_UPLOAD_SKIPPED reason=r2_settings_unset missing={name}"]


def test_client_error_escapes_the_entry_point(snapshot_file, caplog):
    error = RuntimeError("AccessDenied")

    class FailingClient:
        def put_object(self, **kwargs):
            raise error

    caplog.set_level(logging.INFO)

    with pytest.raises(RuntimeError) as raised:
        snapshot_upload.run_cli([], make_client=lambda settings: FailingClient(), load_schedule=no_schedule)

    assert raised.value is error
    assert upload_messages(caplog) == []


def test_default_client_is_boto3_against_the_account_r2_endpoint(monkeypatch, snapshot_file):
    client = FakeClient()
    calls = []

    def boto3_client(service, **kwargs):
        calls.append((service, kwargs))
        return client

    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=boto3_client))
    monkeypatch.setenv("R2_ACCOUNT_ID", "  test-account\n")

    snapshot_upload.run_cli([], load_schedule=no_schedule)

    assert calls == [
        (
            "s3",
            {
                "endpoint_url": "https://test-account.r2.cloudflarestorage.com",
                "aws_access_key_id": "test-key-id",
                "aws_secret_access_key": "test-secret",
                "region_name": "auto",
            },
        )
    ]
    assert [put["Body"] for put in client.puts] == [SNAPSHOT_BYTES]
