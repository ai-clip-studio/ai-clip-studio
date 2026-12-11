from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Optional

from app.core.config import get_settings


@dataclass
class StoredObjectInfo:
    object_key: str
    backend: str
    size_bytes: int
    sha256_checksum: str
    local_path: Optional[Path] = None


def compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class StorageService:
    """
    Permanent durable object storage abstraction.
    Supports:
      - 'local': immutable permanent directory tree with SHA-256 verification
      - 's3': AWS S3 / MinIO / Cloudflare R2 / Supabase Storage S3 via boto3
    NOTE: Automatic expiration or cleanup of generated clips is explicitly disabled.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.backend = self.settings.STORAGE_BACKEND.lower().strip()
        self.local_root = Path(self.settings.LOCAL_STORAGE_DIR).resolve()
        self.local_root.mkdir(parents=True, exist_ok=True)
        self._s3_client = None

    def _get_s3_client(self):
        if self._s3_client is None:
            import boto3

            kwargs = {
                "region_name": self.settings.S3_REGION or "us-east-1",
                "aws_access_key_id": self.settings.S3_ACCESS_KEY_ID,
                "aws_secret_access_key": self.settings.S3_SECRET_ACCESS_KEY,
            }
            if self.settings.S3_ENDPOINT_URL:
                kwargs["endpoint_url"] = self.settings.S3_ENDPOINT_URL
            self._s3_client = boto3.client("s3", **kwargs)
        return self._s3_client

    def resolve_local_path(self, object_key: str) -> Path:
        clean_key = object_key.lstrip("/\\")
        target = (self.local_root / clean_key).resolve()
        if not str(target).startswith(str(self.local_root)):
            raise ValueError("Invalid object key: path traversal detected")
        return target

    def save_file(self, src_path: Path, object_key: str, content_type: str = "application/octet-stream") -> StoredObjectInfo:
        if not src_path.exists():
            raise FileNotFoundError(f"Source file not found: {src_path}")

        size_bytes = src_path.stat().st_size
        checksum = compute_sha256(src_path)

        if self.backend == "s3":
            client = self._get_s3_client()
            client.upload_file(
                str(src_path),
                self.settings.S3_BUCKET,
                object_key,
                ExtraArgs={"ContentType": content_type},
            )
            # Also mirror a working local cache only if needed, or return key directly
            return StoredObjectInfo(
                object_key=object_key,
                backend="s3",
                size_bytes=size_bytes,
                sha256_checksum=checksum,
                local_path=None,
            )

        dest = self.resolve_local_path(object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_dest = dest.with_suffix(dest.suffix + ".tmp")
        shutil.copy2(src_path, tmp_dest)
        os.replace(tmp_dest, dest)
        return StoredObjectInfo(
            object_key=object_key,
            backend="local",
            size_bytes=size_bytes,
            sha256_checksum=checksum,
            local_path=dest,
        )

    def save_stream(self, stream: BinaryIO, object_key: str, content_type: str = "application/octet-stream") -> StoredObjectInfo:
        dest = self.resolve_local_path(object_key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_dest = dest.with_suffix(dest.suffix + ".tmp")

        hasher = hashlib.sha256()
        total_bytes = 0
        with open(tmp_dest, "wb") as out:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                hasher.update(chunk)
                total_bytes += len(chunk)

        os.replace(tmp_dest, dest)
        checksum = hasher.hexdigest()

        if self.backend == "s3":
            client = self._get_s3_client()
            client.upload_file(
                str(dest),
                self.settings.S3_BUCKET,
                object_key,
                ExtraArgs={"ContentType": content_type},
            )
            dest.unlink(missing_ok=True)
            return StoredObjectInfo(
                object_key=object_key,
                backend="s3",
                size_bytes=total_bytes,
                sha256_checksum=checksum,
                local_path=None,
            )

        return StoredObjectInfo(
            object_key=object_key,
            backend="local",
            size_bytes=total_bytes,
            sha256_checksum=checksum,
            local_path=dest,
        )

    def ensure_local_copy(self, object_key: str, temp_dir: Path) -> Path:
        """Obtain a readable local file path for FFmpeg processing without mutating stored object."""
        if self.backend == "s3":
            temp_dir.mkdir(parents=True, exist_ok=True)
            local_target = temp_dir / Path(object_key).name
            client = self._get_s3_client()
            client.download_file(self.settings.S3_BUCKET, object_key, str(local_target))
            return local_target
        local_path = self.resolve_local_path(object_key)
        if not local_path.exists():
            raise FileNotFoundError(f"Stored media object missing: {object_key}")
        return local_path

    def exists(self, object_key: str) -> bool:
        if self.backend == "s3":
            client = self._get_s3_client()
            try:
                client.head_object(Bucket=self.settings.S3_BUCKET, Key=object_key)
                return True
            except Exception:
                return False
        try:
            return self.resolve_local_path(object_key).is_file()
        except ValueError:
            return False

    def verify_integrity(self, object_key: str, expected_sha256: str) -> tuple[bool, Optional[int], str]:
        if self.backend == "s3":
            client = self._get_s3_client()
            try:
                resp = client.head_object(Bucket=self.settings.S3_BUCKET, Key=object_key)
                return True, int(resp.get("ContentLength", 0)), "verified_remote_head"
            except Exception as exc:
                return False, None, f"missing_or_error: {exc}"

        try:
            path = self.resolve_local_path(object_key)
        except ValueError as exc:
            return False, None, str(exc)

        if not path.is_file():
            return False, None, "file_missing"
        actual_sha = compute_sha256(path)
        size_bytes = path.stat().st_size
        if actual_sha != expected_sha256:
            return False, size_bytes, "checksum_mismatch"
        return True, size_bytes, "verified"

    def delete_object(self, object_key: str) -> None:
        """Delete a stored object ONLY when explicitly requested by administrator."""
        if not object_key:
            return
        if self.backend == "s3":
            client = self._get_s3_client()
            try:
                client.delete_object(Bucket=self.settings.S3_BUCKET, Key=object_key)
            except Exception:
                pass
            return
        try:
            path = self.resolve_local_path(object_key)
            if path.is_file():
                path.unlink(missing_ok=True)
        except ValueError:
            pass

    def delete_prefix(self, prefix: str) -> None:
        """Remove an empty or project-scoped folder tree upon explicit administrator confirmation."""
        if not prefix or self.backend == "s3":
            return
        try:
            target = self.resolve_local_path(prefix)
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
        except ValueError:
            pass

    def get_total_usage_bytes(self) -> int:
        if self.backend == "s3":
            return 0
        total = 0
        for p in self.local_root.rglob("*"):
            if p.is_file():
                total += p.stat().st_size
        return total


_storage_instance: Optional[StorageService] = None


def get_storage() -> StorageService:
    global _storage_instance
    if _storage_instance is None:
        _storage_instance = StorageService()
    return _storage_instance
