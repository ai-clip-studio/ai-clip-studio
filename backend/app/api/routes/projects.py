from __future__ import annotations

import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import SESSION_COOKIE_NAME, require_admin
from app.core.config import get_settings
from app.core.security import (
    create_signed_download_token,
    decode_session_token,
    sanitize_filename,
    verify_signed_download_token,
)
from app.db.database import get_db
from app.db.models import (
    ClipOverlay,
    GeneratedClip,
    LogoAsset,
    ProcessingJob,
    Project,
    StorageRecord,
    User,
    VideoSource,
)
from app.services.storage import get_storage
from app.services.video_processor import calculate_clip_segments, probe_media
from app.services.youtube import fetch_youtube_metadata
from app.workers.job_runner import dispatch_processing_job


router = APIRouter(prefix="/api/projects", tags=["projects"])

ALLOWED_VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


class OverlayPayload(BaseModel):
    logo_enabled: bool = False
    logo_asset_id: Optional[int] = None
    logo_position: str = "top-right"
    logo_size_percent: float = Field(default=14.0, ge=3.0, le=60.0)
    logo_opacity: float = Field(default=0.9, ge=0.05, le=1.0)
    logo_custom_x_percent: float = Field(default=85.0, ge=0.0, le=100.0)
    logo_custom_y_percent: float = Field(default=5.0, ge=0.0, le=100.0)

    text_enabled: bool = False
    text_content: Optional[str] = Field(default="", max_length=500)
    font_family: str = "DejaVu Sans"
    font_size: int = Field(default=42, ge=14, le=120)
    font_color: str = "#FFFFFF"
    background_color: str = "#000000"
    background_opacity: float = Field(default=0.55, ge=0.0, le=1.0)
    text_align: str = "center"
    text_position: str = "bottom"
    text_custom_x_percent: float = Field(default=50.0, ge=0.0, le=100.0)
    text_custom_y_percent: float = Field(default=84.0, ge=0.0, le=100.0)
    text_outline: bool = True
    text_shadow: bool = True
    text_start_seconds: Optional[float] = Field(default=None, ge=0.0)
    text_end_seconds: Optional[float] = Field(default=None, ge=0.0)
    top_text_enabled: bool = False
    top_text_content: Optional[str] = Field(default="", max_length=500)
    bottom_text_enabled: bool = False
    bottom_text_content: Optional[str] = Field(default="", max_length=500)


class ProjectCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    youtube_url: Optional[str] = Field(default=None, max_length=512)
    clip_duration_seconds: float = Field(default=30.0, ge=2.0, le=600.0)
    aspect_ratio: str = Field(default="9:16", pattern=r"^(9:16|1:1|16:9)$")
    resolution: str = Field(default="1080p", pattern=r"^(720p|1080p|original)$")
    quality: str = Field(default="high", pattern=r"^(high|balanced|compact)$")
    crop_position: str = Field(default="center", pattern=r"^(top|center|bottom|left|right|custom)$")
    crop_offset_percent: float = Field(default=50.0, ge=0.0, le=100.0)
    notes: Optional[str] = Field(default=None, max_length=2000)
    overlay: Optional[OverlayPayload] = None


class ProjectUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    clip_duration_seconds: Optional[float] = Field(default=None, ge=2.0, le=600.0)
    aspect_ratio: Optional[str] = Field(default=None, pattern=r"^(9:16|1:1|16:9)$")
    resolution: Optional[str] = Field(default=None, pattern=r"^(720p|1080p|original)$")
    quality: Optional[str] = Field(default=None, pattern=r"^(high|balanced|compact)$")
    crop_position: Optional[str] = Field(default=None, pattern=r"^(top|center|bottom|left|right|custom)$")
    crop_offset_percent: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    notes: Optional[str] = Field(default=None, max_length=2000)
    overlay: Optional[OverlayPayload] = None


class AttachAuthorizedMediaRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    rights_attested: bool = True


def _serialize_project(db: Session, p: Project) -> Dict[str, Any]:
    src = db.scalar(select(VideoSource).where(VideoSource.project_id == p.id))
    ov = db.scalar(select(ClipOverlay).where(ClipOverlay.project_id == p.id))
    latest_job = db.scalar(
        select(ProcessingJob).where(ProcessingJob.project_id == p.id).order_by(ProcessingJob.created_at.desc()).limit(1)
    )
    clips_count = db.scalar(select(func.count(GeneratedClip.id)).where(GeneratedClip.project_id == p.id)) or 0

    duration_for_preview = None
    if src:
        duration_for_preview = src.actual_duration_seconds or src.metadata_duration_seconds
    segments_preview = []
    if duration_for_preview and duration_for_preview > 0:
        segs = calculate_clip_segments(duration_for_preview, p.clip_duration_seconds)
        segments_preview = [
            {
                "part_number": s.part_number,
                "start_seconds": s.start_seconds,
                "end_seconds": s.end_seconds,
                "duration_seconds": s.duration_seconds,
            }
            for s in segs
        ]

    zip_tok, zip_exp = create_signed_download_token("zip", p.id, 86400)
    return {
        "id": p.id,
        "title": p.title,
        "youtube_url": p.youtube_url,
        "clip_duration_seconds": p.clip_duration_seconds,
        "expected_clip_count": len(segments_preview) if segments_preview else p.expected_clip_count,
        "clips_count": clips_count,
        "signed_zip_url": f"/api/projects/{p.id}/download-zip?token={zip_tok}&exp={zip_exp}" if clips_count > 0 else None,
        "aspect_ratio": p.aspect_ratio,
        "resolution": p.resolution,
        "quality": p.quality,
        "crop_position": p.crop_position,
        "crop_offset_percent": p.crop_offset_percent,
        "status": p.status,
        "progress_percent": p.progress_percent,
        "notes": p.notes,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
        "video_source": {
            "id": src.id,
            "youtube_url": src.youtube_url,
            "youtube_video_id": src.youtube_video_id,
            "video_title": src.video_title,
            "channel_name": src.channel_name,
            "thumbnail_url": src.thumbnail_url,
            "metadata_duration_seconds": src.metadata_duration_seconds,
            "metadata_source": src.metadata_source,
            "metadata_status": src.metadata_status,
            "metadata_error": src.metadata_error,
            "authorization_status": src.authorization_status,
            "authorization_notes": src.authorization_notes,
            "authorized_source_type": src.authorized_source_type,
            "source_original_filename": src.source_original_filename,
            "source_file_size_bytes": src.source_file_size_bytes,
            "actual_duration_seconds": src.actual_duration_seconds,
            "source_width": src.source_width,
            "source_height": src.source_height,
            "has_audio": src.has_audio,
            "rights_attested": src.rights_attested,
        }
        if src
        else None,
        "overlay": {
            "logo_enabled": ov.logo_enabled,
            "logo_asset_id": ov.logo_asset_id,
            "logo_position": ov.logo_position,
            "logo_size_percent": ov.logo_size_percent,
            "logo_opacity": ov.logo_opacity,
            "logo_custom_x_percent": ov.logo_custom_x_percent,
            "logo_custom_y_percent": ov.logo_custom_y_percent,
            "text_enabled": ov.text_enabled,
            "text_content": ov.text_content or "",
            "font_family": ov.font_family,
            "font_size": ov.font_size,
            "font_color": ov.font_color,
            "background_color": ov.background_color,
            "background_opacity": ov.background_opacity,
            "text_align": ov.text_align,
            "text_position": ov.text_position,
            "text_custom_x_percent": ov.text_custom_x_percent,
            "text_custom_y_percent": ov.text_custom_y_percent,
            "text_outline": ov.text_outline,
            "text_shadow": ov.text_shadow,
            "text_start_seconds": ov.text_start_seconds,
            "text_end_seconds": ov.text_end_seconds,
            "top_text_enabled": ov.top_text_enabled,
            "top_text_content": ov.top_text_content or "",
            "bottom_text_enabled": ov.bottom_text_enabled,
            "bottom_text_content": ov.bottom_text_content or "",
        }
        if ov
        else None,
        "latest_job": {
            "id": latest_job.id,
            "status": latest_job.status,
            "progress_percent": latest_job.progress_percent,
            "total_clips": latest_job.total_clips,
            "completed_clips": latest_job.completed_clips,
            "current_part": latest_job.current_part,
            "last_completed_part": latest_job.last_completed_part,
            "error_message": latest_job.error_message,
            "created_at": latest_job.created_at.isoformat(),
        }
        if latest_job
        else None,
        "segments_preview": segments_preview,
    }


@router.get("")
def list_projects(
    search: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(Project).where(Project.user_id == admin.id).order_by(Project.created_at.desc())
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(Project.title.ilike(q) | Project.youtube_url.ilike(q))
    if status_filter and status_filter.strip():
        stmt = stmt.where(Project.status == status_filter.strip())

    projects = list(db.scalars(stmt).all())
    return {"projects": [_serialize_project(db, p) for p in projects]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    yt_meta = None
    if payload.youtube_url and payload.youtube_url.strip():
        yt_meta = await fetch_youtube_metadata(payload.youtube_url.strip())

    expected_count = 0
    if yt_meta and yt_meta.duration_seconds:
        expected_count = len(calculate_clip_segments(yt_meta.duration_seconds, payload.clip_duration_seconds))

    project = Project(
        user_id=admin.id,
        title=payload.title.strip(),
        youtube_url=yt_meta.canonical_url if yt_meta and yt_meta.canonical_url else payload.youtube_url,
        clip_duration_seconds=payload.clip_duration_seconds,
        expected_clip_count=expected_count,
        aspect_ratio=payload.aspect_ratio,
        resolution=payload.resolution,
        quality=payload.quality,
        crop_position=payload.crop_position,
        crop_offset_percent=payload.crop_offset_percent,
        status="draft",
        notes=payload.notes,
    )
    db.add(project)
    db.flush()

    source = VideoSource(
        project_id=project.id,
        youtube_url=yt_meta.canonical_url if yt_meta and yt_meta.canonical_url else payload.youtube_url,
        youtube_video_id=yt_meta.video_id if yt_meta else None,
        video_title=yt_meta.title if yt_meta else payload.title.strip(),
        channel_name=yt_meta.channel_name if yt_meta else None,
        thumbnail_url=yt_meta.thumbnail_url if yt_meta else None,
        metadata_duration_seconds=yt_meta.duration_seconds if yt_meta else None,
        metadata_source=yt_meta.metadata_source if yt_meta else "manual",
        metadata_status=yt_meta.metadata_status if yt_meta else "no_youtube_url",
        metadata_error=yt_meta.error_message if yt_meta else None,
        raw_metadata_json=yt_meta.raw_metadata if yt_meta else None,
        authorization_status="requires_authorized_media",
        authorization_notes=(
            yt_meta.authorization_message
            if yt_meta
            else "Upload or attach an authorized media file to begin video processing."
        ),
    )
    db.add(source)

    ov_in = payload.overlay or OverlayPayload()
    if ov_in.logo_asset_id is not None:
        logo = db.get(LogoAsset, ov_in.logo_asset_id)
        if not logo:
            raise HTTPException(status_code=400, detail="Selected logo asset not found.")

    overlay = ClipOverlay(
        project_id=project.id,
        **ov_in.model_dump(),
    )
    db.add(overlay)
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.get("/{project_id}")
def get_project(
    project_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project not found.")
    return _serialize_project(db, project)


@router.patch("/{project_id}")
def update_project(
    project_id: int,
    payload: ProjectUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project not found.")

    if payload.title is not None:
        project.title = payload.title.strip()
    if payload.clip_duration_seconds is not None:
        project.clip_duration_seconds = payload.clip_duration_seconds
    if payload.aspect_ratio is not None:
        project.aspect_ratio = payload.aspect_ratio
    if payload.resolution is not None:
        project.resolution = payload.resolution
    if payload.quality is not None:
        project.quality = payload.quality
    if payload.crop_position is not None:
        project.crop_position = payload.crop_position
    if payload.crop_offset_percent is not None:
        project.crop_offset_percent = payload.crop_offset_percent
    if payload.notes is not None:
        project.notes = payload.notes

    src = db.scalar(select(VideoSource).where(VideoSource.project_id == project.id))
    dur = (src.actual_duration_seconds or src.metadata_duration_seconds) if src else None
    if dur and dur > 0:
        project.expected_clip_count = len(calculate_clip_segments(dur, project.clip_duration_seconds))

    if payload.overlay is not None:
        ov = db.scalar(select(ClipOverlay).where(ClipOverlay.project_id == project.id))
        if ov is None:
            ov = ClipOverlay(project_id=project.id)
            db.add(ov)
        if payload.overlay.logo_asset_id is not None:
            logo = db.get(LogoAsset, payload.overlay.logo_asset_id)
            if not logo:
                raise HTTPException(status_code=400, detail="Selected logo asset not found.")
        for k, v in payload.overlay.model_dump().items():
            setattr(ov, k, v)

    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.post("/{project_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate_project(
    project_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    src_proj = db.get(Project, project_id)
    if not src_proj or src_proj.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project not found.")

    src_video = db.scalar(select(VideoSource).where(VideoSource.project_id == src_proj.id))
    src_ov = db.scalar(select(ClipOverlay).where(ClipOverlay.project_id == src_proj.id))

    dup = Project(
        user_id=admin.id,
        title=f"{src_proj.title} (Copy)",
        youtube_url=src_proj.youtube_url,
        clip_duration_seconds=src_proj.clip_duration_seconds,
        expected_clip_count=src_proj.expected_clip_count,
        aspect_ratio=src_proj.aspect_ratio,
        resolution=src_proj.resolution,
        quality=src_proj.quality,
        crop_position=src_proj.crop_position,
        crop_offset_percent=src_proj.crop_offset_percent,
        status="draft",
        notes=src_proj.notes,
    )
    db.add(dup)
    db.flush()

    if src_video:
        db.add(
            VideoSource(
                project_id=dup.id,
                youtube_url=src_video.youtube_url,
                youtube_video_id=src_video.youtube_video_id,
                video_title=src_video.video_title,
                channel_name=src_video.channel_name,
                thumbnail_url=src_video.thumbnail_url,
                metadata_duration_seconds=src_video.metadata_duration_seconds,
                metadata_source=src_video.metadata_source,
                metadata_status=src_video.metadata_status,
                authorization_status=src_video.authorization_status,
                authorization_notes=src_video.authorization_notes,
                authorized_source_type=src_video.authorized_source_type,
                source_storage_key=src_video.source_storage_key,
                source_original_filename=src_video.source_original_filename,
                source_file_size_bytes=src_video.source_file_size_bytes,
                source_sha256=src_video.source_sha256,
                actual_duration_seconds=src_video.actual_duration_seconds,
                source_width=src_video.source_width,
                source_height=src_video.source_height,
                has_audio=src_video.has_audio,
                rights_attested=src_video.rights_attested,
            )
        )
    if src_ov:
        db.add(
            ClipOverlay(
                project_id=dup.id,
                logo_enabled=src_ov.logo_enabled,
                logo_asset_id=src_ov.logo_asset_id,
                logo_position=src_ov.logo_position,
                logo_size_percent=src_ov.logo_size_percent,
                logo_opacity=src_ov.logo_opacity,
                logo_custom_x_percent=src_ov.logo_custom_x_percent,
                logo_custom_y_percent=src_ov.logo_custom_y_percent,
                text_enabled=src_ov.text_enabled,
                text_content=src_ov.text_content,
                font_family=src_ov.font_family,
                font_size=src_ov.font_size,
                font_color=src_ov.font_color,
                background_color=src_ov.background_color,
                background_opacity=src_ov.background_opacity,
                text_align=src_ov.text_align,
                text_position=src_ov.text_position,
                text_custom_x_percent=src_ov.text_custom_x_percent,
                text_custom_y_percent=src_ov.text_custom_y_percent,
                text_outline=src_ov.text_outline,
                text_shadow=src_ov.text_shadow,
                text_start_seconds=src_ov.text_start_seconds,
                text_end_seconds=src_ov.text_end_seconds,
                top_text_enabled=src_ov.top_text_enabled,
                top_text_content=src_ov.top_text_content,
                bottom_text_enabled=src_ov.bottom_text_enabled,
                bottom_text_content=src_ov.bottom_text_content,
            )
        )

    db.commit()
    db.refresh(dup)
    return _serialize_project(db, dup)


@router.post("/{project_id}/upload-source")
def upload_authorized_source(
    project_id: int,
    file: UploadFile = File(...),
    rights_attested: bool = Form(default=True),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project not found.")

    if not rights_attested:
        raise HTTPException(
            status_code=400,
            detail="You must confirm authorization/ownership rights for the uploaded media file.",
        )

    clean_name = sanitize_filename(file.filename or "source.mp4", fallback="source.mp4")
    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported video format '{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_VIDEO_EXTS))}",
        )

    settings = get_settings()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024

    tmp_dir = Path(tempfile.mkdtemp(prefix="aiclip_upload_"))
    tmp_path = tmp_dir / clean_name
    try:
        total_written = 0
        with open(tmp_path, "wb") as out:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                total_written += len(chunk)
                if total_written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Uploaded file exceeds maximum allowed size of {settings.MAX_UPLOAD_MB} MB.",
                    )
                out.write(chunk)

        try:
            probe = probe_media(tmp_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid or unreadable media file: {exc}")

        storage = get_storage()
        object_key = f"projects/{project.id}/source/{clean_name}"
        stored = storage.save_file(tmp_path, object_key, content_type=file.content_type or "video/mp4")

        src = db.scalar(select(VideoSource).where(VideoSource.project_id == project.id))
        if src is None:
            src = VideoSource(project_id=project.id)
            db.add(src)

        src.authorization_status = "authorized"
        src.authorization_notes = f"Authorized local upload verified ({clean_name})."
        src.authorized_source_type = "uploaded_file"
        src.source_storage_key = stored.object_key
        src.source_original_filename = clean_name
        src.source_file_size_bytes = stored.size_bytes
        src.source_sha256 = stored.sha256_checksum
        src.actual_duration_seconds = probe.duration_seconds
        src.source_width = probe.width
        src.source_height = probe.height
        src.has_audio = probe.has_audio
        src.rights_attested = True

        existing_sr = db.scalar(select(StorageRecord).where(StorageRecord.object_key == stored.object_key))
        if existing_sr is None:
            db.add(
                StorageRecord(
                    object_key=stored.object_key,
                    storage_backend=stored.backend,
                    entity_type="source",
                    entity_id=project.id,
                    mime_type=file.content_type or "video/mp4",
                    size_bytes=stored.size_bytes,
                    sha256_checksum=stored.sha256_checksum,
                    integrity_status="verified",
                    last_verified_at=datetime.now(timezone.utc),
                )
            )
        else:
            existing_sr.size_bytes = stored.size_bytes
            existing_sr.sha256_checksum = stored.sha256_checksum
            existing_sr.last_verified_at = datetime.now(timezone.utc)

        segments = calculate_clip_segments(probe.duration_seconds, project.clip_duration_seconds)
        project.expected_clip_count = len(segments)
        db.commit()
        db.refresh(project)
        return _serialize_project(db, project)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@router.post("/{project_id}/attach-authorized-media")
def attach_authorized_local_media(
    project_id: int,
    payload: AttachAuthorizedMediaRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project not found.")

    if not payload.rights_attested:
        raise HTTPException(status_code=400, detail="Rights attestation is required.")

    settings = get_settings()
    auth_dir = Path(settings.AUTHORIZED_MEDIA_DIR).resolve()
    candidate = (auth_dir / Path(payload.filename).name).resolve()
    if not str(candidate).startswith(str(auth_dir)) or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Authorized media file not found in server library.")

    if candidate.suffix.lower() not in ALLOWED_VIDEO_EXTS:
        raise HTTPException(status_code=400, detail="Unsupported video file format.")

    probe = probe_media(candidate)
    storage = get_storage()
    object_key = f"projects/{project.id}/source/{sanitize_filename(candidate.name)}"
    stored = storage.save_file(candidate, object_key, content_type="video/mp4")

    src = db.scalar(select(VideoSource).where(VideoSource.project_id == project.id))
    if src is None:
        src = VideoSource(project_id=project.id)
        db.add(src)

    src.authorization_status = "authorized"
    src.authorization_notes = f"Authorized server media library file attached ({candidate.name})."
    src.authorized_source_type = "authorized_local_path"
    src.source_storage_key = stored.object_key
    src.source_original_filename = candidate.name
    src.source_file_size_bytes = stored.size_bytes
    src.source_sha256 = stored.sha256_checksum
    src.actual_duration_seconds = probe.duration_seconds
    src.source_width = probe.width
    src.source_height = probe.height
    src.has_audio = probe.has_audio
    src.rights_attested = True

    existing_sr = db.scalar(select(StorageRecord).where(StorageRecord.object_key == stored.object_key))
    if existing_sr is None:
        db.add(
            StorageRecord(
                object_key=stored.object_key,
                storage_backend=stored.backend,
                entity_type="source",
                entity_id=project.id,
                mime_type="video/mp4",
                size_bytes=stored.size_bytes,
                sha256_checksum=stored.sha256_checksum,
                integrity_status="verified",
                last_verified_at=datetime.now(timezone.utc),
            )
        )

    project.expected_clip_count = len(calculate_clip_segments(probe.duration_seconds, project.clip_duration_seconds))
    db.commit()
    db.refresh(project)
    return _serialize_project(db, project)


@router.post("/{project_id}/start")
def start_project_processing(
    project_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project not found.")

    src = db.scalar(select(VideoSource).where(VideoSource.project_id == project.id))
    if not src or src.authorization_status != "authorized" or not src.source_storage_key:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                "Cannot start processing: no authorized media file is attached. "
                "YouTube URLs provide metadata and embed preview only; please upload an authorized MP4/MOV/MKV/WebM file first."
            ),
        )

    storage = get_storage()
    if not storage.exists(src.source_storage_key):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Authorized source media file is missing from permanent storage.",
        )

    active_job = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.project_id == project.id,
            ProcessingJob.status.in_(["queued", "processing"]),
        )
    )
    if active_job:
        raise HTTPException(status_code=409, detail="A processing job is already active for this project.")

    total_clips = 0
    if src.actual_duration_seconds:
        total_clips = len(calculate_clip_segments(src.actual_duration_seconds, project.clip_duration_seconds))

    job = ProcessingJob(
        project_id=project.id,
        status="queued",
        total_clips=total_clips,
        completed_clips=0,
        current_part=0,
        last_completed_part=0,
        progress_percent=0.0,
    )
    db.add(job)
    project.status = "queued"
    project.progress_percent = 0.0
    project.expected_clip_count = total_clips
    db.commit()
    db.refresh(job)

    dispatch_processing_job(job.id)
    return {
        "message": "Processing job started.",
        "job_id": job.id,
        "project_id": project.id,
        "status": job.status,
        "total_clips": job.total_clips,
    }


@router.get("/{project_id}/download-zip")
def download_project_folder_zip(
    project_id: int,
    background_tasks: BackgroundTasks,
    token: Optional[str] = Query(default=None),
    exp: Optional[int] = Query(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """Download all generated MP4 parts in a single project folder ZIP archive without deleting anything."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project folder not found.")

    if token and exp is not None:
        if not verify_signed_download_token("zip", project_id, token, exp):
            raise HTTPException(status_code=403, detail="Signed folder download link is invalid or expired.")
    else:
        jwt_token = session_cookie
        if not jwt_token and authorization and authorization.lower().startswith("bearer "):
            jwt_token = authorization.split(" ", 1)[1].strip()
        payload = decode_session_token(jwt_token) if jwt_token else None
        if not payload or int(payload.get("sub", 0)) != project.user_id:
            raise HTTPException(status_code=401, detail="Authentication required.")

    clips = list(
        db.scalars(
            select(GeneratedClip)
            .where(GeneratedClip.project_id == project.id, GeneratedClip.processing_status == "completed")
            .order_by(GeneratedClip.part_number.asc())
        ).all()
    )
    if not clips:
        raise HTTPException(status_code=404, detail="No generated clips found inside this folder yet.")

    storage = get_storage()
    folder_name = sanitize_filename(project.title, fallback=f"project_{project.id}")
    tmp_dir = Path(tempfile.mkdtemp(prefix=f"aiclip_zip_{project.id}_"))
    zip_path = tmp_dir / f"{folder_name}.zip"

    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_STORED) as zf:
        for clip in clips:
            local_mp4 = storage.ensure_local_copy(clip.storage_key, tmp_dir / "files")
            arc_name = f"{folder_name}/Part_{clip.part_number:02d}.mp4"
            zf.write(local_mp4, arcname=arc_name)

    background_tasks.add_task(shutil.rmtree, tmp_dir, True)
    return FileResponse(
        zip_path,
        media_type="application/zip",
        filename=f"{folder_name}.zip",
        headers={"Content-Disposition": f'attachment; filename="{folder_name}.zip"'},
    )


@router.delete("/{project_id}")
def delete_project_folder(
    project_id: int,
    confirm: bool = Query(default=False),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """
    Explicit administrator deletion of a project folder and all its generated clips/files.
    Requires ?confirm=true to prevent accidental deletion.
    """
    if not confirm:
        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation (?confirm=true) is required to permanently delete a project folder.",
        )

    project = db.get(Project, project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Project folder not found.")

    active_job = db.scalar(
        select(ProcessingJob).where(
            ProcessingJob.project_id == project.id,
            ProcessingJob.status.in_(["queued", "processing"]),
        )
    )
    if active_job:
        raise HTTPException(
            status_code=409,
            detail="Cannot delete folder while processing is running. Cancel the active job first.",
        )

    storage = get_storage()
    keys_to_delete: List[str] = []

    src = db.scalar(select(VideoSource).where(VideoSource.project_id == project.id))
    if src and src.source_storage_key:
        keys_to_delete.append(src.source_storage_key)

    clips = list(db.scalars(select(GeneratedClip).where(GeneratedClip.project_id == project.id)).all())
    for c in clips:
        if c.storage_key:
            keys_to_delete.append(c.storage_key)
        if c.thumbnail_key:
            keys_to_delete.append(c.thumbnail_key)

    for key in keys_to_delete:
        storage.delete_object(key)
        sr = db.scalar(select(StorageRecord).where(StorageRecord.object_key == key))
        if sr:
            db.delete(sr)

    storage.delete_prefix(f"projects/{project.id}")
    db.delete(project)
    db.commit()

    return {"message": f"Project folder '{project.title}' and its clips were deleted.", "deleted_project_id": project_id}
