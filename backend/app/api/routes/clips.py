from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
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
from app.db.models import GeneratedClip, Project, PublishingHistory, User
from app.services.storage import get_storage


router = APIRouter(prefix="/api/clips", tags=["clips"])

VALID_STATUSES = {"Saved", "Pending", "Downloaded", "Shared", "Published", "Failed"}


class ClipStatusUpdateRequest(BaseModel):
    publishing_status: str
    platform: str = Field(default="Manual", max_length=64)
    post_url: Optional[str] = Field(default=None, max_length=1024)
    notes: Optional[str] = Field(default=None, max_length=2000)


class ShareClipRequest(BaseModel):
    platform: str = Field(default="Browser Share", max_length=64)
    ttl_seconds: int = Field(default=86400, ge=300, le=604800)


class MetaPublishRequest(BaseModel):
    platform: str = Field(pattern=r"^(Instagram|Facebook)$")
    caption: Optional[str] = Field(default="", max_length=2200)


def _authorize_clip_media_access(
    clip_id: int,
    token: Optional[str],
    exp: Optional[int],
    session_cookie: Optional[str],
    authorization: Optional[str],
    db: Session,
) -> GeneratedClip:
    clip = db.get(GeneratedClip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")

    if token and exp is not None:
        if verify_signed_download_token("clip", clip_id, token, exp):
            return clip
        raise HTTPException(status_code=403, detail="Signed clip link is invalid or expired.")

    jwt_token = session_cookie
    if not jwt_token and authorization and authorization.lower().startswith("bearer "):
        jwt_token = authorization.split(" ", 1)[1].strip()
    if not jwt_token:
        raise HTTPException(status_code=401, detail="Authentication or valid signed link required.")
    payload = decode_session_token(jwt_token)
    if not payload or "sub" not in payload:
        raise HTTPException(status_code=401, detail="Invalid or expired session.")
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Unauthorized.")
    return clip


def _serialize_clip(c: GeneratedClip, project: Optional[Project], include_signed: bool = False) -> dict:
    data = {
        "id": c.id,
        "project_id": c.project_id,
        "project_title": project.title if project else f"Project #{c.project_id}",
        "job_id": c.job_id,
        "part_number": c.part_number,
        "title": c.title,
        "start_seconds": c.start_seconds,
        "end_seconds": c.end_seconds,
        "duration_seconds": c.duration_seconds,
        "aspect_ratio": c.aspect_ratio,
        "resolution": c.resolution,
        "storage_key": c.storage_key,
        "file_size_bytes": c.file_size_bytes,
        "sha256_checksum": c.sha256_checksum,
        "processing_status": c.processing_status,
        "publishing_status": c.publishing_status,
        "download_count": c.download_count,
        "share_count": c.share_count,
        "is_permanently_saved": c.is_permanently_saved,
        "stream_url": f"/api/clips/{c.id}/stream",
        "download_url": f"/api/clips/{c.id}/download",
        "thumbnail_url": f"/api/clips/{c.id}/thumbnail" if c.thumbnail_key else None,
        "created_at": c.created_at.isoformat(),
        "updated_at": c.updated_at.isoformat(),
    }
    if include_signed:
        tok, exp = create_signed_download_token("clip", c.id, 86400)
        data["signed_stream_url"] = f"/api/clips/{c.id}/stream?token={tok}&exp={exp}"
        data["signed_download_url"] = f"/api/clips/{c.id}/download?token={tok}&exp={exp}"
        if c.thumbnail_key:
            data["signed_thumbnail_url"] = f"/api/clips/{c.id}/thumbnail?token={tok}&exp={exp}"
    return data


@router.get("")
def list_clips(
    project_id: Optional[int] = Query(default=None),
    publishing_status: Optional[str] = Query(default=None),
    aspect_ratio: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    sort_by: str = Query(default="created_at", pattern=r"^(part_number|created_at|project|publishing_status)$"),
    sort_dir: str = Query(default="desc", pattern=r"^(asc|desc)$"),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = (
        select(GeneratedClip)
        .join(Project, GeneratedClip.project_id == Project.id)
        .where(Project.user_id == admin.id)
    )
    if project_id is not None:
        stmt = stmt.where(GeneratedClip.project_id == project_id)
    if publishing_status and publishing_status.strip():
        stmt = stmt.where(GeneratedClip.publishing_status == publishing_status.strip())
    if aspect_ratio and aspect_ratio.strip():
        stmt = stmt.where(GeneratedClip.aspect_ratio == aspect_ratio.strip())
    if search and search.strip():
        q = f"%{search.strip()}%"
        stmt = stmt.where(GeneratedClip.title.ilike(q) | Project.title.ilike(q))

    if sort_by == "part_number":
        order_col = GeneratedClip.part_number
    elif sort_by == "project":
        order_col = Project.title
    elif sort_by == "publishing_status":
        order_col = GeneratedClip.publishing_status
    else:
        order_col = GeneratedClip.created_at

    stmt = stmt.order_by(order_col.asc() if sort_dir == "asc" else order_col.desc(), GeneratedClip.part_number.asc())
    clips = list(db.scalars(stmt).all())
    project_map = {p.id: p for p in db.scalars(select(Project).where(Project.user_id == admin.id)).all()}

    return {"clips": [_serialize_clip(c, project_map.get(c.project_id), include_signed=True) for c in clips]}


@router.get("/{clip_id}")
def get_clip_detail(
    clip_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    clip = db.get(GeneratedClip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    project = db.get(Project, clip.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Clip not found.")

    history = list(
        db.scalars(
            select(PublishingHistory)
            .where(PublishingHistory.clip_id == clip.id)
            .order_by(PublishingHistory.created_at.desc())
        ).all()
    )
    data = _serialize_clip(clip, project, include_signed=True)
    data["publishing_history"] = [
        {
            "id": h.id,
            "platform": h.platform,
            "status": h.status,
            "post_url": h.post_url,
            "notes": h.notes,
            "recorded_by": h.recorded_by,
            "created_at": h.created_at.isoformat(),
        }
        for h in history
    ]
    return data


@router.get("/{clip_id}/stream")
def stream_clip(
    clip_id: int,
    request: Request,
    token: Optional[str] = Query(default=None),
    exp: Optional[int] = Query(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    clip = _authorize_clip_media_access(clip_id, token, exp, session_cookie, authorization, db)
    storage = get_storage()
    if storage.backend == "s3":
        url = storage._get_s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": storage.settings.S3_BUCKET, "Key": clip.storage_key},
            ExpiresIn=3600,
        )
        return RedirectResponse(url=url)

    path = storage.resolve_local_path(clip.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Clip file missing from permanent storage.")

    file_size = path.stat().st_size
    range_header = request.headers.get("range")
    if range_header and range_header.startswith("bytes="):
        byte_range = range_header.replace("bytes=", "", 1).split("-", 1)
        start = int(byte_range[0]) if byte_range[0] else 0
        end = int(byte_range[1]) if len(byte_range) > 1 and byte_range[1] else file_size - 1
        end = min(end, file_size - 1)
        if start > end or start >= file_size:
            return Response(status_code=416, headers={"Content-Range": f"bytes */{file_size}"})
        chunk_len = end - start + 1

        def iter_file():
            with open(path, "rb") as f:
                f.seek(start)
                remaining = chunk_len
                while remaining > 0:
                    data = f.read(min(262144, remaining))
                    if not data:
                        break
                    remaining -= len(data)
                    yield data

        return StreamingResponse(
            iter_file(),
            status_code=206,
            media_type="video/mp4",
            headers={
                "Content-Range": f"bytes {start}-{end}/{file_size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk_len),
                "Cache-Control": "private, max-age=3600",
            },
        )

    return FileResponse(
        path,
        media_type="video/mp4",
        headers={"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600"},
    )


@router.get("/{clip_id}/download")
def download_clip(
    clip_id: int,
    token: Optional[str] = Query(default=None),
    exp: Optional[int] = Query(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """
    Download the actual MP4 file while permanently preserving it in storage.
    Never deletes the stored copy or any other clip.
    """
    clip = _authorize_clip_media_access(clip_id, token, exp, session_cookie, authorization, db)
    storage = get_storage()

    clip.download_count += 1
    if clip.publishing_status == "Saved":
        clip.publishing_status = "Downloaded"
    db.add(
        PublishingHistory(
            clip_id=clip.id,
            platform="Local Download",
            status="Downloaded",
            notes=f"Downloaded MP4 file (part {clip.part_number}). Permanent copy preserved.",
        )
    )
    db.commit()

    safe_name = sanitize_filename(f"{clip.title}.mp4", fallback=f"part_{clip.part_number:03d}.mp4")
    if not safe_name.lower().endswith(".mp4"):
        safe_name += ".mp4"

    if storage.backend == "s3":
        url = storage._get_s3_client().generate_presigned_url(
            "get_object",
            Params={
                "Bucket": storage.settings.S3_BUCKET,
                "Key": clip.storage_key,
                "ResponseContentDisposition": f'attachment; filename="{safe_name}"',
            },
            ExpiresIn=3600,
        )
        return RedirectResponse(url=url)

    path = storage.resolve_local_path(clip.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Clip file missing from permanent storage.")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=safe_name,
        headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
    )


@router.get("/{clip_id}/thumbnail")
def get_clip_thumbnail(
    clip_id: int,
    token: Optional[str] = Query(default=None),
    exp: Optional[int] = Query(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    clip = _authorize_clip_media_access(clip_id, token, exp, session_cookie, authorization, db)
    if not clip.thumbnail_key:
        raise HTTPException(status_code=404, detail="Thumbnail not available.")
    storage = get_storage()
    if storage.backend == "s3":
        url = storage._get_s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": storage.settings.S3_BUCKET, "Key": clip.thumbnail_key},
            ExpiresIn=3600,
        )
        return RedirectResponse(url=url)
    path = storage.resolve_local_path(clip.thumbnail_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Thumbnail file missing.")
    return FileResponse(path, media_type="image/jpeg")


@router.post("/{clip_id}/share")
def share_clip(
    clip_id: int,
    payload: ShareClipRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """
    Generate a secure time-limited share link and record a Share event.
    IMPORTANT: Sharing does NOT mark the clip as Published and NEVER deletes any clip.
    """
    clip = db.get(GeneratedClip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    project = db.get(Project, clip.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Clip not found.")

    clip.share_count += 1
    if clip.publishing_status in ("Saved", "Pending", "Downloaded"):
        clip.publishing_status = "Shared"

    db.add(
        PublishingHistory(
            clip_id=clip.id,
            platform=payload.platform,
            status="Shared",
            notes="Generated secure share link / triggered share workflow. Not yet marked as Published.",
            recorded_by=admin.username,
        )
    )
    db.commit()

    settings = get_settings()
    tok, exp = create_signed_download_token("clip", clip.id, payload.ttl_seconds)
    rel_stream = f"/api/clips/{clip.id}/stream?token={tok}&exp={exp}"
    rel_download = f"/api/clips/{clip.id}/download?token={tok}&exp={exp}"

    return {
        "clip_id": clip.id,
        "publishing_status": clip.publishing_status,
        "share_count": clip.share_count,
        "signed_stream_url": f"{settings.BACKEND_URL.rstrip('/')}{rel_stream}",
        "signed_download_url": f"{settings.BACKEND_URL.rstrip('/')}{rel_download}",
        "relative_stream_url": rel_stream,
        "relative_download_url": rel_download,
        "expires_at": exp,
        "note": "Share link generated. Permanent clip remains safely stored in your library. Mark as Published only after confirming the post on your target platform.",
    }


@router.patch("/{clip_id}/status")
def update_clip_status(
    clip_id: int,
    payload: ClipStatusUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if payload.publishing_status not in VALID_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status. Allowed statuses: {', '.join(sorted(VALID_STATUSES))}",
        )
    clip = db.get(GeneratedClip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    project = db.get(Project, clip.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Clip not found.")

    clip.publishing_status = payload.publishing_status
    entry = PublishingHistory(
        clip_id=clip.id,
        platform=payload.platform,
        status=payload.publishing_status,
        post_url=payload.post_url,
        notes=payload.notes,
        recorded_by=admin.username,
    )
    db.add(entry)
    db.commit()
    db.refresh(clip)
    return _serialize_clip(clip, project, include_signed=True)


@router.post("/{clip_id}/publish-meta")
def publish_to_meta(
    clip_id: int,
    payload: MetaPublishRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """
    Official Meta Graph API publishing gate.
    Never claims publication without authorized Meta credentials and verified API confirmation.
    """
    clip = db.get(GeneratedClip, clip_id)
    if not clip:
        raise HTTPException(status_code=404, detail="Clip not found.")
    project = db.get(Project, clip.project_id)
    if not project or project.user_id != admin.id:
        raise HTTPException(status_code=404, detail="Clip not found.")

    settings = get_settings()
    if payload.platform == "Instagram":
        if not settings.META_ACCESS_TOKEN or not settings.META_IG_USER_ID:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "Instagram direct publishing requires official Meta Graph API authorization "
                    "(META_ACCESS_TOKEN and META_IG_USER_ID configured in server environment with "
                    "instagram_content_publish permission and a public HTTPS video URL). "
                    "You can download the MP4 and post manually, then click 'Mark as Published'."
                ),
            )
    else:
        if not settings.META_ACCESS_TOKEN or not settings.META_FB_PAGE_ID:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    "Facebook direct publishing requires official Meta Graph API authorization "
                    "(META_ACCESS_TOKEN and META_FB_PAGE_ID configured in server environment). "
                    "You can download the MP4 and post manually, then click 'Mark as Published'."
                ),
            )

    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=(
            "Meta Graph API tokens detected, but direct container upload requires a publicly reachable HTTPS "
            "S3/CDN URL for Instagram Reels ingestion. Use Download + Mark as Published for local deployments."
        ),
    )
