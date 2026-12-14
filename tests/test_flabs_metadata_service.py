from nba_sheet.services.implementations.fantasylabs.flabs_projection_metadata_service import (
    FlabsProjectionMetadataService,
)
from tests.clock_lock import FIXED_NOW


class _Resp:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _Session:
    def __init__(self, payload):
        self._payload = payload

    def get(self, *_args, **_kwargs):
        return _Resp(self._payload)


class _Logger:
    def __init__(self):
        self.messages = []

    def info(self, msg):
        self.messages.append(msg)

    def warning(self, msg, *_args):
        self.messages.append(msg)


def test_flabs_metadata_service_csv_date_str() -> None:
    payload = [
        {
            "Key": "fantasylabs",
            "Path": "/path",
            "CreatedDate": "2026-01-02T05:00:00Z",
        }
    ]
    service = FlabsProjectionMetadataService(_Session(payload), _Logger())
    data = service.fetch(now=lambda: FIXED_NOW)
    assert data["path"] == "/path"
    assert data["created_date"] == "2026-01-02T05:00:00Z"
    assert data["created_date_source"] == "CreatedDate"
    assert data["csv_date_str"] == "1_2_2026"


def test_flabs_metadata_service_uses_updated_date_when_created_missing() -> None:
    payload = [
        {
            "Key": "fantasylabs",
            "Path": "/path",
            "UpdatedDate": "2026-01-02T05:00:00Z",
        }
    ]
    service = FlabsProjectionMetadataService(_Session(payload), _Logger())
    data = service.fetch(now=lambda: FIXED_NOW)
    assert data["path"] == "/path"
    assert data["created_date"] == "2026-01-02T05:00:00Z"
    assert data["created_date_source"] == "UpdatedDate"
    assert data["csv_date_str"] == "1_2_2026"


def test_flabs_metadata_service_falls_back_when_timestamp_fields_missing() -> None:
    payload = [
        {
            "Key": "fantasylabs",
            "Path": "/path",
        }
    ]
    service = FlabsProjectionMetadataService(_Session(payload), _Logger())
    data = service.fetch(now=lambda: FIXED_NOW)
    assert data["path"] == "/path"
    assert "T" in data["created_date"]
    assert data["created_date"].endswith("Z")
    assert data["created_date_source"] == "fallback:now_utc"
    assert data["csv_date_str"].count("_") == 2
