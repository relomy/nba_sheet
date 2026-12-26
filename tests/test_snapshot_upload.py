import logging
import sys
from types import SimpleNamespace

import pytest

from nba_sheet.cli import snapshot_upload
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
