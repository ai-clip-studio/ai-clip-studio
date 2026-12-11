from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.security import create_signed_download_token
from app.db.database import get_db
from app.db.models import GeneratedClip, ProcessingJob, Project, StorageRecord, User, VideoSource
from app.services.storage import get_storage


router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/summary")
def get_dashboard_summary(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total_projects = db.scalar(select(func.count(Project.id))) or 0
    total_videos = db.scalar(select(func.count(VideoSource.id))) or 0
    total_generated_clips = db.scalar(select(func.count(GeneratedClip.id))) or 0
    total_published_clips = (
        db.scalar(select(func.count(GeneratedClip.id)).where(GeneratedClip.publishing_status == "Published")) or 0
    )
    total_pending_clips = (
        db.scalar(
            select(func.count(GeneratedClip.id)).where(
                GeneratedClip.publishing_status.in_(["Saved", "Pending", "Downloaded", "Shared"])
            )
        )
        or 0
    )
    total_downloaded_clips = (
        db.scalar(select(func.count(GeneratedClip.id)).where(GeneratedClip.download_count > 0)) or 0
    )
    total_saved_clips = (
        db.scalar(select(func.count(GeneratedClip.id)).where(GeneratedClip.is_permanently_saved.is_(True))) or 0
    )

    storage_records_bytes = db.scalar(select(func.coalesce(func.sum(StorageRecord.size_bytes), 0))) or 0
    storage_usage_bytes = max(int(storage_records_bytes), get_storage().get_total_usage_bytes())

    recent_projects_rows = list(
        db.scalars(select(Project).order_by(Project.created_at.desc()).limit(6)).all()
    )
    recent_projects = []
    for p in recent_projects_rows:
        clips_count = db.scalar(select(func.count(GeneratedClip.id)).where(GeneratedClip.project_id == p.id)) or 0
        src = db.scalar(select(VideoSource).where(VideoSource.project_id == p.id))
        recent_projects.append(
            {
                "id": p.id,
                "title": p.title,
                "youtube_url": p.youtube_url,
                "thumbnail_url": src.thumbnail_url if src else None,
                "clip_duration_seconds": p.clip_duration_seconds,
                "expected_clip_count": p.expected_clip_count,
                "clips_count": clips_count,
                "aspect_ratio": p.aspect_ratio,
                "resolution": p.resolution,
                "status": p.status,
                "progress_percent": p.progress_percent,
                "authorization_status": src.authorization_status if src else "requires_authorized_media",
                "created_at": p.created_at.isoformat(),
            }
        )

    recent_clips_rows = list(
        db.scalars(select(GeneratedClip).order_by(GeneratedClip.created_at.desc()).limit(8)).all()
    )
    recent_clips = []
    for c in recent_clips_rows:
        proj = db.get(Project, c.project_id)
        tok, exp = create_signed_download_token("clip", c.id, 86400)
        recent_clips.append(
            {
                "id": c.id,
                "project_id": c.project_id,
                "project_title": proj.title if proj else "Project",
                "part_number": c.part_number,
                "title": c.title,
                "start_seconds": c.start_seconds,
                "end_seconds": c.end_seconds,
                "duration_seconds": c.duration_seconds,
                "aspect_ratio": c.aspect_ratio,
                "resolution": c.resolution,
                "processing_status": c.processing_status,
                "publishing_status": c.publishing_status,
                "download_count": c.download_count,
                "share_count": c.share_count,
                "file_size_bytes": c.file_size_bytes,
                "thumbnail_url": f"/api/clips/{c.id}/thumbnail?token={tok}&exp={exp}" if c.thumbnail_key else None,
                "created_at": c.created_at.isoformat(),
            }
        )

    jobs_rows = list(
        db.scalars(select(ProcessingJob).order_by(ProcessingJob.created_at.desc()).limit(8)).all()
    )
    processing_jobs = []
    for j in jobs_rows:
        proj = db.get(Project, j.project_id)
        processing_jobs.append(
            {
                "id": j.id,
                "project_id": j.project_id,
                "project_title": proj.title if proj else f"Project #{j.project_id}",
                "status": j.status,
                "progress_percent": j.progress_percent,
                "total_clips": j.total_clips,
                "completed_clips": j.completed_clips,
                "current_part": j.current_part,
                "last_completed_part": j.last_completed_part,
                "error_message": j.error_message,
                "created_at": j.created_at.isoformat(),
            }
        )

    return {
        "stats": {
            "total_projects": total_projects,
            "total_videos": total_videos,
            "total_generated_clips": total_generated_clips,
            "total_published_clips": total_published_clips,
            "total_pending_clips": total_pending_clips,
            "total_downloaded_clips": total_downloaded_clips,
            "total_saved_clips": total_saved_clips,
            "storage_usage_bytes": storage_usage_bytes,
        },
        "recent_projects": recent_projects,
        "recent_clips": recent_clips,
        "processing_jobs": processing_jobs,
    }
