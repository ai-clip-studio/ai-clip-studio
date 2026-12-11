from __future__ import annotations

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.database import Base, SessionLocal, engine
from app.db.models import SystemSetting, User


DEFAULT_SYSTEM_SETTINGS = {
    "video_defaults": {
        "clip_duration_seconds": 30,
        "aspect_ratio": "9:16",
        "resolution": "1080p",
        "quality": "high",
        "crop_position": "center",
        "crop_offset_percent": 50,
        "default_logo_id": None,
    },
    "processing_settings": {
        "max_concurrent_jobs": 2,
        "preserve_original_source": True,
        "auto_generate_thumbnails": True,
    },
    "backup_settings": {
        "auto_verify_on_save": True,
        "backup_retention_note": "Permanent library enabled. Clips are never automatically deleted.",
    },
}


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    _ensure_overlay_columns()
    settings = get_settings()

    with SessionLocal() as db:
        _seed_admin(db, settings)
        _seed_settings(db)
        db.commit()


def _ensure_overlay_columns() -> None:
    """Safely add new top/bottom message columns to existing databases."""
    inspector = inspect(engine)
    if "clip_overlays" not in inspector.get_table_names():
        return
    existing_cols = {col["name"] for col in inspector.get_columns("clip_overlays")}
    needed = [
        ("top_text_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("top_text_content", "TEXT"),
        ("bottom_text_enabled", "BOOLEAN NOT NULL DEFAULT FALSE"),
        ("bottom_text_content", "TEXT"),
    ]
    with engine.begin() as conn:
        for col_name, col_def in needed:
            if col_name not in existing_cols:
                conn.execute(text(f"ALTER TABLE clip_overlays ADD COLUMN {col_name} {col_def}"))


def _seed_admin(db: Session, settings) -> None:
    existing_user = db.scalar(select(User).limit(1))
    if existing_user is None:
        admin = User(
            username=settings.ADMIN_USERNAME,
            email=settings.ADMIN_EMAIL,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            role="admin",
            is_active=True,
        )
        db.add(admin)


def _seed_settings(db: Session) -> None:
    for key, val in DEFAULT_SYSTEM_SETTINGS.items():
        existing = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if existing is None:
            db.add(SystemSetting(key=key, value_json=val))
