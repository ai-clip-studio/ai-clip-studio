from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.db.database import get_db
from app.db.models import GeneratedClip, Project, PublishingHistory, User


router = APIRouter(prefix="/api/publishing", tags=["publishing"])

VALID_STATUSES = {"Saved", "Pending", "Downloaded", "Shared", "Published", "Failed"}


class PublishingRecordCreate(BaseModel):
    clip_id: int
    platform: str = Field(min_length=1, max_length=64)
    status: str
    post_url: Optional[str] = Field(default=None, max_length=1024)
    notes: Optional[str] = Field(default=None, max_length=2000)


@router.get("/history")
def get_publishing_history(
    status_filter: Optional[str] = Query(default=None),
    platform: Optional[str] = Query(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = (
        select(PublishingHistory, GeneratedClip, Project)
        .join(GeneratedClip, PublishingHistory.clip_id == GeneratedClip.id)
        .join(Project, GeneratedClip.project_id == Project.id)
        .where(Project.user_id == admin.id)
        .order_by(PublishingHistory.created_at.desc())
        .limit(200)
    )
    if status_filter and status_filter.strip():
        stmt = stmt.where(PublishingHistory.status == status_filter.strip())
    if platform and platform.strip():
        stmt = stmt.where(PublishingHistory.platform.ilike(f"%{platform.strip()}%"))

    rows = db.execute(stmt).all()
    items = []
    for hist, clip, proj in rows:
        items.append(
            {
                "id": hist.id,
                "clip_id": clip.id,
                "project_id": proj.id,
                "project_title": proj.title,
                "part_number": clip.part_number,
                "clip_title": clip.title,
                "platform": hist.platform,
                "status": hist.status,
                "post_url": hist.post_url,
                "notes": hist.notes,
                "recorded_by": hist.recorded_by,
                "created_at": hist.created_at.isoformat(),
            }
        )
    return {"history": items}


@router.post("/record")
def create_publishing_record(
    payload: PublishingRecordCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Allowed: {', '.join(sorted(VALID_STATUSES))}",
        )
    clip = db.get(GeneratedClip, payload.clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    proj = db.get(Project, clip.project_id)
    if not proj or proj.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Clip not found.")

    clip.publishing_status = payload.status
    entry = PublishingHistory(
        clip_id=clip.id,
        platform=payload.platform.strip(),
        status=payload.status,
        post_url=payload.post_url.strip() if payload.post_url else None,
        notes=payload.notes.strip() if payload.notes else None,
        recorded_by=admin.username,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)

    return {
        "id": entry.id,
        "clip_id": clip.id,
        "platform": entry.platform,
        "status": entry.status,
        "post_url": entry.post_url,
        "notes": entry.notes,
        "recorded_by": entry.recorded_by,
        "created_at": entry.created_at.isoformat(),
    }
