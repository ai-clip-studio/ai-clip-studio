from __future__ import annotations

import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from typing import Optional

from fastapi import APIRouter, Cookie, Depends, File, Header, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import SESSION_COOKIE_NAME, require_admin
from app.core.security import (
    create_signed_download_token,
    decode_session_token,
    sanitize_filename,
    verify_signed_download_token,
)
from app.db.database import get_db
from app.db.models import LogoAsset, StorageRecord, User
from app.services.storage import get_storage


router = APIRouter(prefix="/api/logos", tags=["logos"])

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _serialize_logo(l: LogoAsset) -> dict:
    tok, exp = create_signed_download_token("logo", l.id, 86400)
    return {
        "id": l.id,
        "original_filename": l.original_filename,
        "mime_type": l.mime_type,
        "width": l.width,
        "height": l.height,
        "file_size_bytes": l.file_size_bytes,
        "url": f"/api/logos/{l.id}/file?token={tok}&exp={exp}",
        "created_at": l.created_at.isoformat(),
    }


@router.get("")
def list_logos(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    logos = list(
        db.scalars(select(LogoAsset).where(LogoAsset.user_id == admin.id).order_by(LogoAsset.created_at.desc())).all()
    )
    return {"logos": [_serialize_logo(l) for l in logos]}


@router.post("")
def upload_logo(
    file: UploadFile = File(...),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    clean_name = sanitize_filename(file.filename or "logo.png", fallback="logo.png")
    ext = Path(clean_name).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported logo format. Allowed formats: PNG, JPG, JPEG, WebP.",
        )

    tmp_dir = Path(tempfile.mkdtemp(prefix="aiclip_logo_"))
    tmp_path = tmp_dir / clean_name
    try:
        total = 0
        max_bytes = 15 * 1024 * 1024
        with open(tmp_path, "wb") as out:
            while True:
                chunk = file.file.read(256 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise HTTPException(status_code=413, detail="Logo image exceeds 15 MB limit.")
                out.write(chunk)

        try:
            with Image.open(tmp_path) as img:
                img.verify()
            with Image.open(tmp_path) as img:
                width, height = img.size
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid or corrupted image file.")

        storage = get_storage()
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        object_key = f"logos/{admin.id}/{stamp}_{clean_name}"
        mime = file.content_type or f"image/{ext.lstrip('.')}"
        stored = storage.save_file(tmp_path, object_key, content_type=mime)

        logo = LogoAsset(
            user_id=admin.id,
            original_filename=clean_name,
            storage_key=stored.object_key,
            mime_type=mime,
            width=width,
            height=height,
            file_size_bytes=stored.size_bytes,
            sha256_checksum=stored.sha256_checksum,
        )
        db.add(logo)
        db.flush()

        db.add(
            StorageRecord(
                object_key=stored.object_key,
                storage_backend=stored.backend,
                entity_type="logo",
                entity_id=logo.id,
                mime_type=mime,
                size_bytes=stored.size_bytes,
                sha256_checksum=stored.sha256_checksum,
                integrity_status="verified",
                last_verified_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        db.refresh(logo)

        return _serialize_logo(logo)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@router.get("/{logo_id}/file")
def get_logo_file(
    logo_id: int,
    token: Optional[str] = Query(default=None),
    exp: Optional[int] = Query(default=None),
    session_cookie: Optional[str] = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    logo = db.get(LogoAsset, logo_id)
    if not logo:
        raise HTTPException(status_code=404, detail="Logo not found.")

    if token and exp is not None:
        if not verify_signed_download_token("logo", logo_id, token, exp):
            raise HTTPException(status_code=403, detail="Invalid or expired logo link.")
    else:
        jwt_token = session_cookie
        if not jwt_token and authorization and authorization.lower().startswith("bearer "):
            jwt_token = authorization.split(" ", 1)[1].strip()
        payload = decode_session_token(jwt_token) if jwt_token else None
        if not payload or int(payload.get("sub", 0)) != logo.user_id:
            raise HTTPException(status_code=401, detail="Authentication required.")
    storage = get_storage()
    if storage.backend == "s3":
        url = storage._get_s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": storage.settings.S3_BUCKET, "Key": logo.storage_key},
            ExpiresIn=3600,
        )
        return RedirectResponse(url=url)
    path = storage.resolve_local_path(logo.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Logo file missing from storage.")
    return FileResponse(path, media_type=logo.mime_type)
