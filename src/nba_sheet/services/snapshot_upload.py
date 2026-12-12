"""Upload the latest browser snapshot to its one Cloudflare R2 object (docs/deploy-dashboard.md)."""

from __future__ import annotations

import logging
import os
from dataclasses import astuple, dataclass
from pathlib import Path
from typing import Protocol

# The dashboard Worker reads this key; renaming it breaks the Worker silently.
SNAPSHOT_KEY = "browser_snapshot.json"
# In R2Settings field order.
R2_ENV_NAMES = ("R2_BUCKET", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")

logger = logging.getLogger(__name__)


class ObjectStoreClient(Protocol):
    """The one S3 operation the upload needs; boto3's S3 client satisfies it."""

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str) -> object: ...


@dataclass(frozen=True)
class R2Settings:
    bucket: str
    account_id: str
    access_key_id: str
    secret_access_key: str

    @classmethod
    def from_env(cls) -> R2Settings:
        """Read the settings, stripped; an unset one is an empty string."""
        return cls(*(os.getenv(name, "").strip() for name in R2_ENV_NAMES))

    def unset_names(self) -> list[str]:
        return [name for name, value in zip(R2_ENV_NAMES, astuple(self), strict=True) if not value]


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


def upload_snapshot(path: Path, client: ObjectStoreClient, bucket: str) -> None:
    """Overwrite the snapshot object with the file's bytes; client errors propagate."""
    body = path.read_bytes()
    client.put_object(Bucket=bucket, Key=SNAPSHOT_KEY, Body=body, ContentType="application/json")
    logger.info("SNAPSHOT_UPLOADED bucket=%s key=%s bytes=%d", bucket, SNAPSHOT_KEY, len(body))
