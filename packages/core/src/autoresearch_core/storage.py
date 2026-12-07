"""S3-compatible object storage behind a small adapter (ADR-003).

Works with SeaweedFS locally and AWS S3 in the cloud. Keys are opaque and must never be returned by the API.
Workspace isolation: callers pass a workspace ID and the adapter refuses keys outside that workspace's prefix.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from typing import Any, BinaryIO

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from autoresearch_core.settings import Settings


class StorageError(Exception):
    pass


class KeyOutsideWorkspace(StorageError):
    pass


@dataclass(frozen=True)
class StoredObject:
    key: str
    size_bytes: int
    sha256: str


def workspace_prefix(workspace_id: uuid.UUID) -> str:
    return f"ws/{workspace_id}/"


class ObjectStorage:
    def __init__(self, client: Any, bucket: str):
        self._s3 = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, s: Settings) -> ObjectStorage:
        client = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url,
            region_name=s.s3_region,
            aws_access_key_id=s.s3_access_key_id.get_secret_value(),
            aws_secret_access_key=s.s3_secret_access_key.get_secret_value(),
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=3,
                read_timeout=30,
            ),
        )
        return cls(client, s.s3_bucket)

    # --- health / bootstrap -------------------------------------------------------------------------
    def check(self) -> None:
        """Raise if the bucket is unreachable. Used by /readyz."""
        try:
            self._s3.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            raise StorageError(f"bucket check failed: {exc.response.get('Error', {}).get('Code', 'unknown')}") from exc

    def ensure_bucket(self, name: str | None = None) -> None:
        bucket = name or self.bucket
        try:
            self._s3.head_bucket(Bucket=bucket)
        except ClientError:
            self._s3.create_bucket(Bucket=bucket)

    # --- objects ------------------------------------------------------------------------------------
    @staticmethod
    def _guard(workspace_id: uuid.UUID, key: str) -> None:
        if not key.startswith(workspace_prefix(workspace_id)) or ".." in key:
            raise KeyOutsideWorkspace("object key is outside the caller's workspace")

    def put(self, workspace_id: uuid.UUID, key: str, body: BinaryIO, content_type: str) -> StoredObject:
        self._guard(workspace_id, key)
        digest = hashlib.sha256()
        size = 0
        for chunk in iter(lambda: body.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
        body.seek(0)
        self._s3.upload_fileobj(body, self.bucket, key, ExtraArgs={"ContentType": content_type})
        return StoredObject(key=key, size_bytes=size, sha256=digest.hexdigest())

    def get_bytes(self, workspace_id: uuid.UUID, key: str) -> bytes:
        self._guard(workspace_id, key)
        obj = self._s3.get_object(Bucket=self.bucket, Key=key)
        data: bytes = obj["Body"].read()
        return data

    def open_stream(self, workspace_id: uuid.UUID, key: str) -> Any:
        """Streaming body (``iter_chunks``/``close``) for large downloads without loading them into memory."""
        self._guard(workspace_id, key)
        return self._s3.get_object(Bucket=self.bucket, Key=key)["Body"]

    def delete(self, workspace_id: uuid.UUID, key: str) -> None:
        self._guard(workspace_id, key)
        self._s3.delete_object(Bucket=self.bucket, Key=key)
