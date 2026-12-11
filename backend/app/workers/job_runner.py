from __future__ import annotations

import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Optional

from sqlalchemy import select

from app.core.config import get_settings
from app.db.database import SessionLocal
from app.db.models import (
    ClipOverlay,
    GeneratedClip,
    LogoAsset,
    ProcessingJob,
    Project,
    StorageRecord,
    VideoSource,
)
from app.services.storage import get_storage
from app.services.video_processor import (
    OverlayConfig,
    calculate_clip_segments,
    probe_media,
    render_clip_part,
)


_executor: Optional[ThreadPoolExecutor] = None
_active_jobs_lock = Lock()
_active_job_ids: set[int] = set()


def get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        settings = get_settings()
        _executor = ThreadPoolExecutor(max_workers=max(1, settings.MAX_CONCURRENT_JOBS), thread_name_prefix="clip-worker")
    return _executor


def dispatch_processing_job(job_id: int) -> None:
    settings = get_settings()
    if settings.USE_CELERY:
        from app.workers.celery_app import process_clip_job_task

        task = process_clip_job_task.delay(job_id)
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job:
                job.celery_task_id = task.id
                db.commit()
    else:
        get_executor().submit(execute_processing_job, job_id)


def mark_stale_jobs_interrupted() -> int:
    """
    On backend startup, any job left in 'processing' state from a previous process
    is marked 'interrupted' without deleting or corrupting completed clips.
    """
    count = 0
    with SessionLocal() as db:
        stale_jobs = list(
            db.scalars(select(ProcessingJob).where(ProcessingJob.status.in_(["processing", "queued"]))).all()
        )
        for job in stale_jobs:
            job.status = "interrupted"
            job.error_message = (
                f"Processing interrupted at part {job.current_part or job.last_completed_part + 1}. "
                f"{job.completed_clips} completed clip(s) safely preserved. Click Resume to continue."
            )
            project = db.get(Project, job.project_id)
            if project and project.status == "processing":
                project.status = "interrupted"
            count += 1
        if count:
            db.commit()
    return count


def execute_processing_job(job_id: int) -> None:
    with _active_jobs_lock:
        if job_id in _active_job_ids:
            return
        _active_job_ids.add(job_id)

    storage = get_storage()
    work_dir = Path(tempfile.mkdtemp(prefix=f"aiclip_job_{job_id}_"))

    try:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if not job:
                return
            project = db.get(Project, job.project_id)
            source = db.scalar(select(VideoSource).where(VideoSource.project_id == job.project_id))
            overlay_row = db.scalar(select(ClipOverlay).where(ClipOverlay.project_id == job.project_id))

            if not project or not source:
                job.status = "failed"
                job.error_message = "Project or video source record missing."
                db.commit()
                return

            if source.authorization_status != "authorized" or not source.source_storage_key:
                job.status = "failed"
                job.error_message = (
                    "Authorized media file is missing. YouTube metadata/embed cannot be used as an MP4 source. "
                    "Please upload or attach an authorized media file."
                )
                project.status = "failed"
                db.commit()
                return

            if not storage.exists(source.source_storage_key):
                job.status = "failed"
                job.error_message = f"Authorized source file '{source.source_storage_key}' was not found in storage."
                project.status = "failed"
                db.commit()
                return

            job.status = "processing"
            job.cancel_requested = False
            job.error_message = None
            if job.started_at is None:
                job.started_at = datetime.now(timezone.utc)
            project.status = "processing"
            db.commit()

            local_source_path = storage.ensure_local_copy(source.source_storage_key, work_dir / "source")
            probe = probe_media(local_source_path)

            source.actual_duration_seconds = probe.duration_seconds
            source.source_width = probe.width
            source.source_height = probe.height
            source.has_audio = probe.has_audio

            segments = calculate_clip_segments(probe.duration_seconds, project.clip_duration_seconds)
            total_clips = len(segments)
            project.expected_clip_count = total_clips
            job.total_clips = total_clips
            db.commit()

            # Build OverlayConfig (including local logo copy if enabled)
            overlay_cfg = OverlayConfig()
            if overlay_row:
                logo_local_path: Optional[Path] = None
                if overlay_row.logo_enabled and overlay_row.logo_asset_id:
                    logo_asset = db.get(LogoAsset, overlay_row.logo_asset_id)
                    if logo_asset and storage.exists(logo_asset.storage_key):
                        logo_local_path = storage.ensure_local_copy(logo_asset.storage_key, work_dir / "logo")

                overlay_cfg = OverlayConfig(
                    logo_enabled=bool(overlay_row.logo_enabled and logo_local_path is not None),
                    logo_path=logo_local_path,
                    logo_position=overlay_row.logo_position,
                    logo_size_percent=overlay_row.logo_size_percent,
                    logo_opacity=overlay_row.logo_opacity,
                    logo_custom_x_percent=overlay_row.logo_custom_x_percent,
                    logo_custom_y_percent=overlay_row.logo_custom_y_percent,
                    text_enabled=overlay_row.text_enabled,
                    text_content=overlay_row.text_content or "",
                    font_family=overlay_row.font_family,
                    font_size=overlay_row.font_size,
                    font_color=overlay_row.font_color,
                    background_color=overlay_row.background_color,
                    background_opacity=overlay_row.background_opacity,
                    text_align=overlay_row.text_align,
                    text_position=overlay_row.text_position,
                    text_custom_x_percent=overlay_row.text_custom_x_percent,
                    text_custom_y_percent=overlay_row.text_custom_y_percent,
                    text_outline=overlay_row.text_outline,
                    text_shadow=overlay_row.text_shadow,
                    text_start_seconds=overlay_row.text_start_seconds,
                    text_end_seconds=overlay_row.text_end_seconds,
                    top_text_enabled=overlay_row.top_text_enabled,
                    top_text_content=overlay_row.top_text_content or "",
                    bottom_text_enabled=overlay_row.bottom_text_enabled,
                    bottom_text_content=overlay_row.bottom_text_content or "",
                )

            aspect_ratio = project.aspect_ratio
            resolution = project.resolution
            quality = project.quality
            crop_position = project.crop_position
            crop_offset_percent = project.crop_offset_percent
            project_title = project.title
            project_id = project.id

        # Process each segment sequentially, committing after each clip for crash-safe resumption
        for seg in segments:
            with SessionLocal() as db:
                job = db.get(ProcessingJob, job_id)
                project = db.get(Project, project_id)
                if not job or not project:
                    return

                if job.cancel_requested:
                    job.status = "cancelled"
                    job.error_message = f"Cancelled by administrator after completing {job.completed_clips} of {job.total_clips} clips."
                    project.status = "cancelled"
                    db.commit()
                    return

                # Check if this part was already completed & stored in an earlier run
                existing_clip = db.scalar(
                    select(GeneratedClip).where(
                        GeneratedClip.project_id == project_id,
                        GeneratedClip.job_id == job_id,
                        GeneratedClip.part_number == seg.part_number,
                    )
                )
                if existing_clip and storage.exists(existing_clip.storage_key):
                    job.last_completed_part = max(job.last_completed_part, seg.part_number)
                    db.commit()
                    continue

                job.current_part = seg.part_number
                db.commit()

            part_filename = f"part_{seg.part_number:03d}.mp4"
            thumb_filename = f"part_{seg.part_number:03d}.jpg"
            temp_mp4 = work_dir / part_filename
            temp_thumb = work_dir / thumb_filename

            render_clip_part(
                source_path=local_source_path,
                output_path=temp_mp4,
                thumbnail_path=temp_thumb,
                segment=seg,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                quality=quality,
                crop_position=crop_position,
                crop_offset_percent=crop_offset_percent,
                src_probe=probe,
                overlay=overlay_cfg,
                work_dir=work_dir / "tmp_text",
            )

            clip_key = f"projects/{project_id}/jobs/{job_id}/clips/{part_filename}"
            thumb_key = f"projects/{project_id}/jobs/{job_id}/thumbs/{thumb_filename}"

            stored_clip = storage.save_file(temp_mp4, clip_key, content_type="video/mp4")
            stored_thumb = None
            if temp_thumb.exists():
                stored_thumb = storage.save_file(temp_thumb, thumb_key, content_type="image/jpeg")

            # Clean temp part files immediately (permanent files live in StorageService!)
            temp_mp4.unlink(missing_ok=True)
            temp_thumb.unlink(missing_ok=True)

            with SessionLocal() as db:
                job = db.get(ProcessingJob, job_id)
                project = db.get(Project, project_id)
                if not job or not project:
                    return

                existing_clip = db.scalar(
                    select(GeneratedClip).where(
                        GeneratedClip.project_id == project_id,
                        GeneratedClip.job_id == job_id,
                        GeneratedClip.part_number == seg.part_number,
                    )
                )
                if existing_clip is None:
                    clip_row = GeneratedClip(
                        project_id=project_id,
                        job_id=job_id,
                        part_number=seg.part_number,
                        title=f"{project_title} - Part {seg.part_number:02d}",
                        start_seconds=seg.start_seconds,
                        end_seconds=seg.end_seconds,
                        duration_seconds=seg.duration_seconds,
                        aspect_ratio=aspect_ratio,
                        resolution=resolution,
                        storage_key=stored_clip.object_key,
                        thumbnail_key=stored_thumb.object_key if stored_thumb else None,
                        file_size_bytes=stored_clip.size_bytes,
                        sha256_checksum=stored_clip.sha256_checksum,
                        processing_status="completed",
                        publishing_status="Saved",
                        is_permanently_saved=True,
                    )
                    db.add(clip_row)
                    db.flush()

                    for obj_key, ent_type, mime, info in [
                        (stored_clip.object_key, "clip", "video/mp4", stored_clip),
                        *(
                            [(stored_thumb.object_key, "thumbnail", "image/jpeg", stored_thumb)]
                            if stored_thumb
                            else []
                        ),
                    ]:
                        existing_sr = db.scalar(select(StorageRecord).where(StorageRecord.object_key == obj_key))
                        if existing_sr is None:
                            db.add(
                                StorageRecord(
                                    object_key=obj_key,
                                    storage_backend=info.backend,
                                    entity_type=ent_type,
                                    entity_id=clip_row.id,
                                    mime_type=mime,
                                    size_bytes=info.size_bytes,
                                    sha256_checksum=info.sha256_checksum,
                                    integrity_status="verified",
                                    last_verified_at=datetime.now(timezone.utc),
                                )
                            )
                        else:
                            existing_sr.entity_id = clip_row.id
                            existing_sr.size_bytes = info.size_bytes
                            existing_sr.sha256_checksum = info.sha256_checksum
                            existing_sr.integrity_status = "verified"
                            existing_sr.last_verified_at = datetime.now(timezone.utc)
                else:
                    existing_clip.file_size_bytes = stored_clip.size_bytes
                    existing_clip.sha256_checksum = stored_clip.sha256_checksum
                    existing_clip.processing_status = "completed"

                completed_count = len(
                    list(
                        db.scalars(
                            select(GeneratedClip.id).where(
                                GeneratedClip.job_id == job_id,
                                GeneratedClip.processing_status == "completed",
                            )
                        ).all()
                    )
                )
                job.completed_clips = completed_count
                job.last_completed_part = seg.part_number
                pct = round((completed_count / max(1, job.total_clips)) * 100.0, 2)
                job.progress_percent = pct
                project.progress_percent = pct
                db.commit()

        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            project = db.get(Project, project_id)
            if job and project:
                job.status = "completed"
                job.progress_percent = 100.0
                job.completed_at = datetime.now(timezone.utc)
                project.status = "completed"
                project.progress_percent = 100.0
                db.commit()

    except Exception as exc:
        with SessionLocal() as db:
            job = db.get(ProcessingJob, job_id)
            if job:
                job.status = "failed"
                job.error_message = str(exc)
                project = db.get(Project, job.project_id)
                if project:
                    project.status = "failed"
                db.commit()
    finally:
        with _active_jobs_lock:
            _active_job_ids.discard(job_id)
        shutil.rmtree(work_dir, ignore_errors=True)
