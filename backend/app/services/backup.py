from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
    BackupLog,
    ClipOverlay,
    GeneratedClip,
    LogoAsset,
    ProcessingJob,
    Project,
    PublishingHistory,
    StorageRecord,
    SystemSetting,
    VideoSource,
)
from app.services.storage import get_storage


def run_integrity_verification(db: Session) -> Dict[str, Any]:
    """Verify every stored permanent object against its recorded SHA-256 checksum."""
    storage = get_storage()
    records = list(db.scalars(select(StorageRecord)).all())
    verified = 0
    missing_or_corrupt: List[Dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    for rec in records:
        ok, size_bytes, status_msg = storage.verify_integrity(rec.object_key, rec.sha256_checksum)
        rec.integrity_status = status_msg
        rec.last_verified_at = now
        if size_bytes is not None:
            rec.size_bytes = size_bytes
        if ok:
            verified += 1
        else:
            missing_or_corrupt.append({"object_key": rec.object_key, "status": status_msg, "entity_type": rec.entity_type})

    log = BackupLog(
        backup_type="integrity_check",
        status="completed" if not missing_or_corrupt else "failed",
        records_count=len(records),
        files_count=verified,
        size_bytes=sum(r.size_bytes for r in records),
        error_message=json.dumps(missing_or_corrupt[:20]) if missing_or_corrupt else None,
    )
    db.add(log)
    db.commit()

    return {
        "total_records": len(records),
        "verified": verified,
        "issues_count": len(missing_or_corrupt),
        "issues": missing_or_corrupt,
        "checked_at": now.isoformat(),
    }


def create_backup_snapshot(db: Session) -> BackupLog:
    """
    Create a durable database JSON manifest + SQLite snapshot (when SQLite) + storage verification report.
    Never modifies or deletes live permanent library objects.
    """
    settings = get_settings()
    storage = get_storage()
    backup_root = Path(settings.BACKUP_DIR).resolve()
    backup_root.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    snapshot_dir = backup_root / f"snapshot_{stamp}"
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    try:
        projects = list(db.scalars(select(Project)).all())
        sources = list(db.scalars(select(VideoSource)).all())
        jobs = list(db.scalars(select(ProcessingJob)).all())
        clips = list(db.scalars(select(GeneratedClip)).all())
        overlays = list(db.scalars(select(ClipOverlay)).all())
        logos = list(db.scalars(select(LogoAsset)).all())
        pub_history = list(db.scalars(select(PublishingHistory)).all())
        storage_records = list(db.scalars(select(StorageRecord)).all())
        sys_settings = list(db.scalars(select(SystemSetting)).all())

        manifest = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "app_name": settings.APP_NAME,
            "storage_backend": settings.STORAGE_BACKEND,
            "counts": {
                "projects": len(projects),
                "video_sources": len(sources),
                "processing_jobs": len(jobs),
                "generated_clips": len(clips),
                "publishing_history": len(pub_history),
                "storage_records": len(storage_records),
            },
            "projects": [
                {
                    "id": p.id,
                    "title": p.title,
                    "youtube_url": p.youtube_url,
                    "clip_duration_seconds": p.clip_duration_seconds,
                    "aspect_ratio": p.aspect_ratio,
                    "resolution": p.resolution,
                    "status": p.status,
                    "created_at": p.created_at.isoformat(),
                }
                for p in projects
            ],
            "generated_clips": [
                {
                    "id": c.id,
                    "project_id": c.project_id,
                    "part_number": c.part_number,
                    "start_seconds": c.start_seconds,
                    "end_seconds": c.end_seconds,
                    "duration_seconds": c.duration_seconds,
                    "storage_key": c.storage_key,
                    "sha256_checksum": c.sha256_checksum,
                    "publishing_status": c.publishing_status,
                    "is_permanently_saved": c.is_permanently_saved,
                }
                for c in clips
            ],
            "storage_records": [
                {
                    "object_key": r.object_key,
                    "entity_type": r.entity_type,
                    "size_bytes": r.size_bytes,
                    "sha256_checksum": r.sha256_checksum,
                }
                for r in storage_records
            ],
            "system_settings": {s.key: s.value_json for s in sys_settings},
        }

        manifest_path = snapshot_dir / "manifest.json"
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")
        manifest_path.write_bytes(manifest_bytes)

        total_size = len(manifest_bytes)
        if settings.DATABASE_URL.startswith("sqlite:///"):
            db_file = Path(settings.DATABASE_URL.replace("sqlite:///", "", 1))
            if db_file.exists():
                db_copy = snapshot_dir / "ai_clip_studio.db"
                shutil.copy2(db_file, db_copy)
                total_size += db_copy.stat().st_size

        # Sync/replicate permanent files into backup mirror when local backend is used
        files_backed = 0
        if storage.backend == "local":
            mirror_dir = backup_root / "permanent_media_mirror"
            mirror_dir.mkdir(parents=True, exist_ok=True)
            for rec in storage_records:
                src = storage.resolve_local_path(rec.object_key)
                if src.is_file():
                    dst = mirror_dir / rec.object_key
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                        shutil.copy2(src, dst)
                    rec.backup_synced = True
                    files_backed += 1
                    total_size += src.stat().st_size

        checksum = hashlib.sha256(manifest_bytes).hexdigest()
        total_records = (
            len(projects) + len(sources) + len(jobs) + len(clips) + len(overlays) + len(logos) + len(pub_history)
        )

        log = BackupLog(
            backup_type="full",
            status="completed",
            target_path=str(snapshot_dir),
            records_count=total_records,
            files_count=files_backed,
            size_bytes=total_size,
            checksum=checksum,
        )
        db.add(log)
        db.commit()
        db.refresh(log)
        return log
    except Exception as exc:
        log = BackupLog(
            backup_type="full",
            status="failed",
            target_path=str(snapshot_dir),
            error_message=str(exc),
        )
        db.add(log)
        db.commit()
        db.refresh(log)
        raise
