from pathlib import Path
from typing import Protocol
from urllib.parse import quote

import httpx

from app.config import get_settings


class StorageBackend(Protocol):
    """Abstraction over local disk or cloud object storage."""

    def save_bytes(self, rel_path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        ...

    def read_bytes(self, stored_path: str) -> bytes:
        ...

    def public_url(self, stored_path: str) -> str:
        ...


class LocalStorageBackend:
    """Stores uploaded and annotated media files on local disk."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, rel_path: str) -> Path:
        clean = rel_path.lstrip("/\\").replace("\\", "/")
        candidate = (self.root / clean).resolve()
        if self.root not in candidate.parents and candidate != self.root:
            raise ValueError(f"Unsafe storage path: {rel_path}")
        return candidate

    def save_bytes(self, rel_path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        target = self._resolve_safe(rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return rel_path.lstrip("/\\").replace("\\", "/")

    def read_bytes(self, stored_path: str) -> bytes:
        target = self._resolve_safe(stored_path)
        return target.read_bytes()

    def public_url(self, stored_path: str) -> str:
        clean = stored_path.lstrip("/\\").replace("\\", "/")
        return f"/api/media/{quote(clean, safe='/')}"


class SupabaseStorageBackend:
    """Optional free-tier Supabase Storage backend for persistent cloud deploys."""

    def __init__(self, url: str, service_key: str, bucket: str):
        self.base_url = url.rstrip("/")
        self.service_key = service_key
        self.bucket = bucket

    def _headers(self, content_type: str = "application/octet-stream") -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.service_key}",
            "apikey": self.service_key,
            "Content-Type": content_type,
            "x-upsert": "true",
        }

    def save_bytes(self, rel_path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean = rel_path.lstrip("/\\").replace("\\", "/")
        endpoint = f"{self.base_url}/storage/v1/object/{self.bucket}/{clean}"
        resp = httpx.post(endpoint, content=data, headers=self._headers(content_type), timeout=20.0)
        resp.raise_for_status()
        return clean

    def read_bytes(self, stored_path: str) -> bytes:
        clean = stored_path.lstrip("/\\").replace("\\", "/")
        endpoint = f"{self.base_url}/storage/v1/object/authenticated/{self.bucket}/{clean}"
        resp = httpx.get(endpoint, headers=self._headers(), timeout=20.0)
        resp.raise_for_status()
        return resp.content

    def public_url(self, stored_path: str) -> str:
        clean = stored_path.lstrip("/\\").replace("\\", "/")
        return f"{self.base_url}/storage/v1/object/public/{self.bucket}/{clean}"


_storage_override: StorageBackend | None = None


def set_storage(backend: StorageBackend | None) -> None:
    global _storage_override
    _storage_override = backend


def get_storage() -> StorageBackend:
    """Return active storage backend based on settings or test override."""
    if _storage_override is not None:
        return _storage_override
    settings = get_settings()
    if settings.storage_backend == "supabase" and settings.supabase_url and settings.supabase_service_key:
        return SupabaseStorageBackend(settings.supabase_url, settings.supabase_service_key, settings.supabase_bucket)
    return LocalStorageBackend(settings.upload_dir)
