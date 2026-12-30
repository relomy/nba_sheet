"""Upload the latest browser snapshot to its one Cloudflare R2 object (docs/deploy-dashboard.md)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field, fields
from typing import Protocol

# The dashboard Worker reads this key; renaming it breaks the Worker silently.
SNAPSHOT_KEY = "browser_snapshot.json"
# The Worker's /api/nfl/* routes read these keys too.
NFL_KEYS = {"Main": "nfl_main.json", "Mini": "nfl_mini.json", "Showdown": "nfl_showdown.json"}

# The Worker's /api/etr-status route reads this key (docs/etr-status.md).
ETR_STATUS_KEY = "etr_status.json"

logger = logging.getLogger(__name__)


class ObjectStoreClient(Protocol):
    """The one S3 operation the upload needs; boto3's S3 client satisfies it."""

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> object: ...


@dataclass(frozen=True)
class R2Settings:
    bucket: str = field(metadata={"env": "R2_BUCKET"})
    account_id: str = field(metadata={"env": "R2_ACCOUNT_ID"})
    access_key_id: str = field(metadata={"env": "R2_ACCESS_KEY_ID"})
    secret_access_key: str = field(metadata={"env": "R2_SECRET_ACCESS_KEY"})

    @classmethod
    def from_env(cls) -> R2Settings:
        """Read the settings, stripped; an unset one is an empty string."""
        return cls(**{f.name: os.getenv(f.metadata["env"], "").strip() for f in fields(cls)})

    def unset_names(self) -> list[str]:
        return [f.metadata["env"] for f in fields(self) if not getattr(self, f.name)]


def r2_client(settings: R2Settings) -> ObjectStoreClient:
    """boto3's S3 client against the account's R2 endpoint."""
    import boto3  # imported lazily so tests and no-op runs never load it

    return boto3.client(
        "s3",
        endpoint_url=f"https://{settings.account_id}.r2.cloudflarestorage.com",
        aws_access_key_id=settings.access_key_id,
        aws_secret_access_key=settings.secret_access_key,
        region_name="auto",
    )


def upload_snapshot(body: bytes, client: ObjectStoreClient, bucket: str, key: str = SNAPSHOT_KEY) -> None:
    """Overwrite the object at this key with these bytes; client errors propagate."""
    client.put_object(Bucket=bucket, Key=key, Body=body, ContentType="application/json")
    logger.info("SNAPSHOT_UPLOADED bucket=%s key=%s bytes=%d", bucket, key, len(body))
