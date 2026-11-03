from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit


class SnapshotStore(Protocol):
    def put(self, content: bytes, media_type: str) -> str: ...

    def read(self, uri: str) -> bytes: ...


class LocalSnapshots:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def put(self, content: bytes, media_type: str) -> str:
        self.root.mkdir(parents=True, exist_ok=True)
        suffix = {"application/pdf": ".pdf", "text/plain": ".txt"}.get(media_type, ".html")
        name = hashlib.sha256(content).hexdigest() + suffix
        destination = self.root / name
        if not destination.exists():
            with tempfile.NamedTemporaryFile(dir=self.root, delete=False) as handle:
                temporary = Path(handle.name)
                handle.write(content)
            try:
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
        return "snapshot://" + name

    def read(self, uri: str) -> bytes:
        if not uri.startswith("snapshot://"):
            raise ValueError("Snapshot URI does not belong to local storage")
        name = uri.removeprefix("snapshot://")
        if not name or Path(name).name != name or "\\" in name or "/" in name:
            raise ValueError("Invalid snapshot name")
        target = (self.root / name).resolve()
        if target.parent != self.root:
            raise ValueError("Snapshot path escapes storage root")
        return target.read_bytes()


class S3Snapshots:
    def __init__(self, bucket: str, prefix: str = "sources", client=None):
        if not bucket or not prefix.strip("/") or ".." in prefix.split("/"):
            raise ValueError("An S3 bucket and safe prefix are required")
        if client is None:
            import boto3

            client = boto3.client("s3")
        self.client = client
        self.bucket = bucket
        self.prefix = prefix.strip("/") + "/"

    def put(self, content: bytes, media_type: str) -> str:
        key = self.prefix + hashlib.sha256(content).hexdigest()
        self.client.put_object(
            Bucket=self.bucket, Key=key, Body=content, ContentType=media_type,
            ServerSideEncryption="AES256",
        )
        return f"s3://{self.bucket}/{key}"

    def read(self, uri: str) -> bytes:
        parsed = urlsplit(uri)
        key = parsed.path.lstrip("/")
        if parsed.scheme != "s3" or parsed.netloc != self.bucket or not key.startswith(self.prefix):
            raise ValueError("Snapshot URI does not belong to configured S3 storage")
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        body = response["Body"]
        try:
            return body.read()
        finally:
            body.close()


def configured_snapshots() -> SnapshotStore:
    bucket = os.getenv("LOKSETU_SOURCE_S3_BUCKET")
    if bucket:
        return S3Snapshots(bucket, os.getenv("LOKSETU_SOURCE_S3_PREFIX", "sources"))
    root = Path(os.getenv(
        "LOKSETU_SOURCE_SNAPSHOT_DIR",
        str(Path(__file__).resolve().parents[2] / ".data" / "source-snapshots"),
    ))
    return LocalSnapshots(root)
