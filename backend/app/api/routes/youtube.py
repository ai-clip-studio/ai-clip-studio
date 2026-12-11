from __future__ import annotations

from pathlib import Path
from typing import List

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import require_admin
from app.core.config import get_settings
from app.db.models import User
from app.services.youtube import fetch_youtube_metadata


router = APIRouter(prefix="/api", tags=["youtube-sources"])


class YouTubeFetchRequest(BaseModel):
    url: str = Field(min_length=3, max_length=512)


@router.post("/youtube/fetch")
async def fetch_youtube_info(
    payload: YouTubeFetchRequest,
    _admin: User = Depends(require_admin),
):
    result = await fetch_youtube_metadata(payload.url)
    return {
        "valid": result.valid,
        "video_id": result.video_id,
        "canonical_url": result.canonical_url,
        "embed_url": result.embed_url,
        "title": result.title,
        "channel_name": result.channel_name,
        "thumbnail_url": result.thumbnail_url,
        "duration_seconds": result.duration_seconds,
        "metadata_source": result.metadata_source,
        "metadata_status": result.metadata_status,
        "error_code": result.error_code,
        "error_message": result.error_message,
        "authorization_status": result.authorization_status,
        "authorization_message": result.authorization_message,
    }


@router.get("/sources/authorized-media")
def list_authorized_media_files(_admin: User = Depends(require_admin)):
    settings = get_settings()
    root = Path(settings.AUTHORIZED_MEDIA_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    allowed_exts = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
    files: List[dict] = []
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix.lower() in allowed_exts:
            files.append(
                {
                    "filename": p.name,
                    "size_bytes": p.stat().st_size,
                }
            )
    return {"directory": str(root), "files": files}
