from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="admin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reset_token_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    reset_token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    projects: Mapped[List["Project"]] = relationship("Project", back_populates="owner")
    logos: Mapped[List["LogoAsset"]] = relationship("LogoAsset", back_populates="owner")


class LogoAsset(Base):
    __tablename__ = "logo_assets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    owner: Mapped["User"] = relationship("User", back_populates="logos")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    youtube_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    clip_duration_seconds: Mapped[float] = mapped_column(Float, default=30.0, nullable=False)
    expected_clip_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), default="9:16", nullable=False)
    resolution: Mapped[str] = mapped_column(String(16), default="1080p", nullable=False)
    quality: Mapped[str] = mapped_column(String(16), default="high", nullable=False)
    crop_position: Mapped[str] = mapped_column(String(32), default="center", nullable=False)
    crop_offset_percent: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="draft", nullable=False, index=True)
    progress_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner: Mapped["User"] = relationship("User", back_populates="projects")
    video_source: Mapped[Optional["VideoSource"]] = relationship(
        "VideoSource", back_populates="project", uselist=False, cascade="all, delete-orphan"
    )
    overlay: Mapped[Optional["ClipOverlay"]] = relationship(
        "ClipOverlay", back_populates="project", uselist=False, cascade="all, delete-orphan"
    )
    jobs: Mapped[List["ProcessingJob"]] = relationship(
        "ProcessingJob", back_populates="project", cascade="all, delete-orphan"
    )
    clips: Mapped[List["GeneratedClip"]] = relationship(
        "GeneratedClip", back_populates="project", cascade="all, delete-orphan"
    )


class VideoSource(Base):
    __tablename__ = "video_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True, nullable=False)
    youtube_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    youtube_video_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    video_title: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    channel_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    thumbnail_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    metadata_duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    metadata_source: Mapped[str] = mapped_column(String(64), default="none", nullable=False)
    metadata_status: Mapped[str] = mapped_column(String(64), default="pending", nullable=False)
    metadata_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    raw_metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)

    # Compliant source-access fields (never bypassed)
    authorization_status: Mapped[str] = mapped_column(String(64), default="requires_authorized_media", nullable=False)
    authorization_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    authorized_source_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # uploaded_file | authorized_local_path | authorized_s3_key
    source_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    source_original_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_file_size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    source_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actual_duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    source_width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source_height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    has_audio: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rights_attested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="video_source")


class ClipOverlay(Base):
    __tablename__ = "clip_overlays"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True, nullable=False)

    # Logo configuration
    logo_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    logo_asset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("logo_assets.id", ondelete="SET NULL"), nullable=True)
    logo_position: Mapped[str] = mapped_column(String(32), default="top-right", nullable=False)
    logo_size_percent: Mapped[float] = mapped_column(Float, default=14.0, nullable=False)
    logo_opacity: Mapped[float] = mapped_column(Float, default=0.9, nullable=False)
    logo_custom_x_percent: Mapped[float] = mapped_column(Float, default=85.0, nullable=False)
    logo_custom_y_percent: Mapped[float] = mapped_column(Float, default=5.0, nullable=False)

    # Text overlay configuration
    text_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    text_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    font_family: Mapped[str] = mapped_column(String(64), default="DejaVu Sans", nullable=False)
    font_size: Mapped[int] = mapped_column(Integer, default=42, nullable=False)
    font_color: Mapped[str] = mapped_column(String(32), default="#FFFFFF", nullable=False)
    background_color: Mapped[str] = mapped_column(String(32), default="#000000", nullable=False)
    background_opacity: Mapped[float] = mapped_column(Float, default=0.55, nullable=False)
    text_align: Mapped[str] = mapped_column(String(16), default="center", nullable=False)
    text_position: Mapped[str] = mapped_column(String(32), default="bottom", nullable=False)
    text_custom_x_percent: Mapped[float] = mapped_column(Float, default=50.0, nullable=False)
    text_custom_y_percent: Mapped[float] = mapped_column(Float, default=84.0, nullable=False)
    text_outline: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    text_shadow: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    text_start_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    text_end_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Dedicated Top & Bottom message fields (can be enabled simultaneously)
    top_text_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    top_text_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bottom_text_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    bottom_text_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="overlay")
    logo_asset: Mapped[Optional["LogoAsset"]] = relationship("LogoAsset")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False, index=True)
    progress_percent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_clips: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completed_clips: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_part: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_completed_part: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    celery_task_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="jobs")
    clips: Mapped[List["GeneratedClip"]] = relationship("GeneratedClip", back_populates="job")


class GeneratedClip(Base):
    __tablename__ = "generated_clips"
    __table_args__ = (
        UniqueConstraint("project_id", "job_id", "part_number", name="uq_project_job_part"),
        Index("ix_generated_clips_project_part", "project_id", "part_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    part_number: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    start_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    end_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(16), nullable=False)
    resolution: Mapped[str] = mapped_column(String(16), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    thumbnail_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="completed", nullable=False, index=True)
    publishing_status: Mapped[str] = mapped_column(String(32), default="Saved", nullable=False, index=True)
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    share_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_permanently_saved: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    project: Mapped["Project"] = relationship("Project", back_populates="clips")
    job: Mapped["ProcessingJob"] = relationship("ProcessingJob", back_populates="clips")
    publishing_entries: Mapped[List["PublishingHistory"]] = relationship(
        "PublishingHistory", back_populates="clip", cascade="all, delete-orphan"
    )


class PublishingHistory(Base):
    __tablename__ = "publishing_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    clip_id: Mapped[int] = mapped_column(ForeignKey("generated_clips.id", ondelete="CASCADE"), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    post_url: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_by: Mapped[str] = mapped_column(String(80), default="admin", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    clip: Mapped["GeneratedClip"] = relationship("GeneratedClip", back_populates="publishing_entries")


class StorageRecord(Base):
    __tablename__ = "storage_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False, index=True)
    storage_backend: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)  # source | clip | thumbnail | logo | backup
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    integrity_status: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    last_verified_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    backup_synced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class SystemSetting(Base):
    __tablename__ = "system_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    value_json: Mapped[Dict[str, Any]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class BackupLog(Base):
    __tablename__ = "backup_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    backup_type: Mapped[str] = mapped_column(String(32), nullable=False)  # full | database | integrity_check
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # completed | failed
    target_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    records_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    files_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    checksum: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
