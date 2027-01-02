"""Файловое хранилище снимков: SHA-256, TTL, удаление просроченных файлов."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from cabinet.models import Snapshot


def snapshot_expiry():
    return timezone.now() + timedelta(days=int(getattr(settings, "SNAPSHOT_TTL_DAYS", 30)))


def write_snapshot_bytes(job_public_id: str, snapshot_id: str, data: bytes) -> tuple[Path, str]:
    digest = hashlib.sha256(data).hexdigest()
    folder = Path(settings.SNAPSHOT_DIR) / job_public_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / snapshot_id
    path.write_bytes(data)
    return path, digest


def read_snapshot_bytes(snap: Snapshot) -> bytes:
    path = Path(snap.storage_path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != snap.sha256:
        raise ValueError("snapshot_hash_mismatch")
    return data


def snapshot_is_expired(snap: Snapshot) -> bool:
    return bool(snap.expires_at and snap.expires_at <= timezone.now())


def purge_expired_snapshots() -> int:
    removed = 0
    now = timezone.now()
    for snap in Snapshot.objects.filter(expires_at__isnull=False, expires_at__lte=now):
        path = Path(snap.storage_path)
        if path.exists():
            path.unlink()
        snap.delete()
        removed += 1
    return removed
