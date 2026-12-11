from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.database import get_db
from app.db.models import ProcessingJob, Project, User
from app.workers.job_runner import dispatch_processing_job


router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def _serialize_job(job: ProcessingJob, project: Project | None) -> dict:
    return {
        "id": job.id,
        "project_id": job.project_id,
        "project_title": project.title if project else f"Project #{job.project_id}",
        "status": job.status,
        "progress_percent": job.progress_percent,
        "total_clips": job.total_clips,
        "completed_clips": job.completed_clips,
        "current_part": job.current_part,
        "last_completed_part": job.last_completed_part,
        "retry_count": job.retry_count,
        "cancel_requested": job.cancel_requested,
        "error_message": job.error_message,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
        "created_at": job.created_at.isoformat(),
        "updated_at": job.updated_at.isoformat(),
    }


@router.get("")
def list_jobs(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    jobs = list(
        db.scalars(
            select(ProcessingJob)
            .join(Project, ProcessingJob.project_id == Project.id)
            .where(Project.user_id == admin.id)
            .order_by(ProcessingJob.created_at.desc())
            .limit(50)
        ).all()
    )
    return {"jobs": [_serialize_job(j, db.get(Project, j.project_id)) for j in jobs]}


@router.get("/{job_id}")
def get_job(job_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    project = db.get(Project, job.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    return _serialize_job(job, project)


@router.post("/{job_id}/cancel")
def cancel_job(job_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    project = db.get(Project, job.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Processing job not found.")

    if job.status in ("completed", "cancelled"):
        return _serialize_job(job, project)

    job.cancel_requested = True
    if job.status == "queued":
        job.status = "cancelled"
        project.status = "cancelled"
    db.commit()
    db.refresh(job)
    return _serialize_job(job, project)


@router.post("/{job_id}/resume")
def resume_job(job_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Processing job not found.")
    project = db.get(Project, job.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Processing job not found.")

    if job.status in ("processing", "queued"):
        raise HTTPException(status_code=409, detail="Job is already running.")
    if job.status == "completed":
        raise HTTPException(status_code=400, detail="Job is already completed.")

    job.status = "queued"
    job.cancel_requested = False
    job.error_message = None
    job.retry_count += 1
    project.status = "queued"
    db.commit()
    db.refresh(job)

    dispatch_processing_job(job.id)
    return _serialize_job(job, project)


@router.post("/{job_id}/retry")
def retry_job(job_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return resume_job(job_id, admin, db)
