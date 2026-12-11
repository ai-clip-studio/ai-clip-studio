from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "AI CLIP STUDIO"
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = "development"
    DEBUG: bool = False

    FRONTEND_URL: str = "http://localhost:3000"
    BACKEND_URL: str = "http://localhost:8000"
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Security
    JWT_SECRET: str = "dev-only-change-jwt-secret-in-production-32chars-min"
    CSRF_SECRET: str = "dev-only-change-csrf-secret-in-production-32chars"
    SIGNED_URL_SECRET: str = "dev-only-change-signed-url-secret-in-production"
    SESSION_EXPIRE_HOURS: int = 24
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS: int = 8
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 300

    # Initial Admin Seeding
    ADMIN_USERNAME: str = "admin"
    ADMIN_EMAIL: str = "admin@aiclipstudio.local"
    ADMIN_PASSWORD: str = "ChangeMe!Admin123"

    # Database
    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'data' / 'ai_clip_studio.db').as_posix()}"

    # Background Queue
    USE_CELERY: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"

    # Storage
    STORAGE_BACKEND: str = "local"
    LOCAL_STORAGE_DIR: str = str(BASE_DIR / "data" / "storage")
    BACKUP_DIR: str = str(BASE_DIR / "data" / "backups")
    AUTHORIZED_MEDIA_DIR: str = str(BASE_DIR / "data" / "authorized_media")
    MAX_UPLOAD_MB: int = 2048

    S3_ENDPOINT_URL: str = ""
    S3_REGION: str = "us-east-1"
    S3_BUCKET: str = "ai-clip-studio-permanent"
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_BACKUP_BUCKET: str = ""

    # Video Processing
    FFMPEG_PATH: str = ""
    FFPROBE_PATH: str = ""
    MAX_CONCURRENT_JOBS: int = 2
    FFMPEG_THREADS: int = 0
    FFMPEG_PRESET_OVERRIDE: str = ""

    # External APIs (server-side only)
    YOUTUBE_API_KEY: str = ""
    META_APP_ID: str = ""
    META_APP_SECRET: str = ""
    META_ACCESS_TOKEN: str = ""
    META_IG_USER_ID: str = ""
    META_FB_PAGE_ID: str = ""

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    def ensure_directories(self) -> None:
        for raw_path in [
            self.LOCAL_STORAGE_DIR,
            self.BACKUP_DIR,
            self.AUTHORIZED_MEDIA_DIR,
            str(BASE_DIR / "data"),
        ]:
            Path(raw_path).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings
