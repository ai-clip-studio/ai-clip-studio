from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.config import get_settings
from app.db.database import get_db
from app.db.models import BackupLog, SystemSetting, User
from app.services.backup import create_backup_snapshot, run_integrity_verification
from app.services.storage import get_storage
from app.services.video_processor import get_ffmpeg_binary, get_ffprobe_binary


router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsUpdatePayload(BaseModel):
    video_defaults: Dict[str, Any] | None = None
    processing_settings: Dict[str, Any] | None = None
    backup_settings: Dict[str, Any] | None = None


@router.get("")
def get_system_settings(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    cfg = get_settings()
    rows = {s.key: s.value_json for s in db.scalars(select(SystemSetting)).all()}
    storage = get_storage()

    return {
        "account": {
            "id": admin.id,
            "username": admin.username,
            "email": admin.email,
            "role": admin.role,
        },
        "defaults": {
            "video_defaults": rows.get("video_defaults", {}),
            "processing_settings": rows.get("processing_settings", {}),
            "backup_settings": rows.get("backup_settings", {}),
        },
        "integrations": {
            "youtube_api_configured": bool(cfg.YOUTUBE_API_KEY),
            "meta_configured": bool(cfg.META_ACCESS_TOKEN and (cfg.META_IG_USER_ID or cfg.META_FB_PAGE_ID)),
            "storage_backend": cfg.STORAGE_BACKEND,
            "s3_bucket": cfg.S3_BUCKET if cfg.STORAGE_BACKEND == "s3" else None,
            "local_storage_dir": cfg.LOCAL_STORAGE_DIR if cfg.STORAGE_BACKEND == "local" else None,
            "backup_dir": cfg.BACKUP_DIR,
            "storage_usage_bytes": storage.get_total_usage_bytes(),
            "queue_mode": "celery_redis" if cfg.USE_CELERY else "persistent_thread_worker",
            "database_engine": "postgresql" if "postgres" in cfg.DATABASE_URL else "sqlite",
            "ffmpeg_available": bool(get_ffmpeg_binary()),
            "ffprobe_available": bool(get_ffprobe_binary()),
        },
        "app_info": {
            "name": cfg.APP_NAME,
            "version": cfg.APP_VERSION,
            "environment": cfg.APP_ENV,
            "permanent_library_policy": "All generated clips are stored permanently until explicitly deleted by the administrator.",
        },
    }


@router.patch("")
def update_system_settings(
    payload: SettingsUpdatePayload,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    updates = {
        "video_defaults": payload.video_defaults,
        "processing_settings": payload.processing_settings,
        "backup_settings": payload.backup_settings,
    }
    for key, value in updates.items():
        if value is not None:
            row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
            if row:
                merged = dict(row.value_json or {})
                merged.update(value)
                row.value_json = merged
            else:
                db.add(SystemSetting(key=key, value_json=value))
    db.commit()
    return {"message": "Settings updated successfully."}


@router.get("/backups")
def list_backups(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logs = list(db.scalars(select(BackupLog).order_by(BackupLog.created_at.desc()).limit(30)).all())
    return {
        "backups": [
            {
                "id": b.id,
                "backup_type": b.backup_type,
                "status": b.status,
                "target_path": b.target_path,
                "records_count": b.records_count,
                "files_count": b.files_count,
                "size_bytes": b.size_bytes,
                "checksum": b.checksum,
                "error_message": b.error_message,
                "created_at": b.created_at.isoformat(),
            }
            for b in logs
        ]
    }


@router.post("/backups/run")
def run_backup_now(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    log = create_backup_snapshot(db)
    return {
        "id": log.id,
        "backup_type": log.backup_type,
        "status": log.status,
        "target_path": log.target_path,
        "records_count": log.records_count,
        "files_count": log.files_count,
        "size_bytes": log.size_bytes,
        "checksum": log.checksum,
        "created_at": log.created_at.isoformat(),
    }


@router.post("/storage/verify")
def verify_storage_integrity(_admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return run_integrity_verification(db)
