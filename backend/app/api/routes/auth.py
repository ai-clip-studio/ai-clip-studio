from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CSRF_COOKIE_NAME, SESSION_COOKIE_NAME, get_current_user
from app.core.config import get_settings
from app.core.security import (
    create_csrf_token,
    create_session_token,
    decode_session_token,
    hash_password,
    login_rate_limiter,
    verify_password,
)
from app.db.database import get_db
from app.db.models import User


router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(min_length=1, max_length=255)


class ResetPasswordRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    reset_token: str = Field(min_length=10, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


def _set_auth_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    settings = get_settings()
    max_age = settings.SESSION_EXPIRE_HOURS * 3600
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=max_age,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,  # Readable by frontend JS to send in X-CSRF-Token header
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        max_age=max_age,
        path="/",
    )


@router.post("/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)):
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_key = f"login:{client_ip}:{payload.username.lower()}"

    allowed, retry_after = login_rate_limiter.check_and_record(
        rate_key,
        settings.LOGIN_RATE_LIMIT_MAX_ATTEMPTS,
        settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts. Please try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.scalar(select(User).where(User.username == payload.username.strip()))
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )

    login_rate_limiter.reset(rate_key)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()

    session_token = create_session_token(user.id, user.username, user.role)
    decoded = decode_session_token(session_token) or {}
    csrf_token = create_csrf_token(decoded.get("jti", ""))
    _set_auth_cookies(response, session_token, csrf_token)

    return {
        "user": {
            "id": user.id,
            "username": user.username,
            "email": user.email,
            "role": user.role,
            "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        },
        "csrf_token": csrf_token,
        "access_token": session_token,
    }


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    return {"message": "Logged out successfully."}


@router.get("/me")
def me(request: Request, response: Response, current_user: User = Depends(get_current_user)):
    jti = getattr(request.state, "session_jti", "")
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not csrf_token:
        csrf_token = create_csrf_token(jti)
        settings = get_settings()
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=csrf_token,
            httponly=False,
            secure=settings.COOKIE_SECURE,
            samesite=settings.COOKIE_SAMESITE,
            max_age=settings.SESSION_EXPIRE_HOURS * 3600,
            path="/",
        )
    return {
        "user": {
            "id": current_user.id,
            "username": current_user.username,
            "email": current_user.email,
            "role": current_user.role,
            "last_login_at": current_user.last_login_at.isoformat() if current_user.last_login_at else None,
            "created_at": current_user.created_at.isoformat(),
        },
        "csrf_token": csrf_token,
    }


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from the current password.",
        )
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"message": "Password updated successfully."}


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    """
    Generate a time-limited password recovery token.
    In self-hosted single-admin environments without SMTP, the server records the hashed
    token and writes a one-time recovery token file into the server's protected data folder
    rather than leaking reset tokens over public HTTP responses.
    """
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    allowed, retry_after = login_rate_limiter.check_and_record(f"forgot:{client_ip}", 5, 300)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Try again in {retry_after} seconds.",
        )

    ident = payload.identifier.strip()
    user = db.scalar(select(User).where((User.username == ident) | (User.email == ident)))
    if user:
        raw_token = secrets.token_urlsafe(24)
        user.reset_token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        user.reset_token_expires_at = datetime.now(timezone.utc) + timedelta(minutes=30)
        db.commit()

        from pathlib import Path

        recovery_file = Path(settings.BACKUP_DIR).resolve().parent / "password_recovery_token.txt"
        recovery_file.write_text(
            f"AI CLIP STUDIO Password Recovery\n"
            f"Username: {user.username}\n"
            f"Reset Token: {raw_token}\n"
            f"Expires At (UTC): {user.reset_token_expires_at.isoformat()}\n",
            encoding="utf-8",
        )

    return {
        "message": (
            "If an account matching that username or email exists, a time-limited recovery token "
            "has been issued to the administrator's server recovery log (data/password_recovery_token.txt) valid for 30 minutes."
        )
    }


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == payload.username.strip()))
    if not user or not user.reset_token_hash or not user.reset_token_expires_at:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired reset token.")

    now = datetime.now(timezone.utc)
    exp = user.reset_token_expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token has expired.")

    candidate_hash = hashlib.sha256(payload.reset_token.strip().encode("utf-8")).hexdigest()
    if not secrets.compare_digest(candidate_hash, user.reset_token_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset token.")

    user.password_hash = hash_password(payload.new_password)
    user.reset_token_hash = None
    user.reset_token_expires_at = None
    db.commit()
    return {"message": "Password has been reset successfully. You may now log in."}
