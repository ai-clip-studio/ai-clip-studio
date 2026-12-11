from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.api.routes import auth, clips, dashboard, jobs, logos, projects, publishing, settings, youtube
from app.core.config import get_settings
from app.db.init_db import init_db
from app.workers.job_runner import mark_stale_jobs_interrupted


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


@asynccontextmanager
async def lifespan(_app: FastAPI):
    cfg = get_settings()
    cfg.ensure_directories()
    init_db()
    mark_stale_jobs_interrupted()
    yield


def create_app() -> FastAPI:
    cfg = get_settings()
    app = FastAPI(
        title=cfg.APP_NAME,
        version=cfg.APP_VERSION,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition", "Content-Range", "Accept-Ranges"],
    )

    app.include_router(auth.router)
    app.include_router(dashboard.router)
    app.include_router(youtube.router)
    app.include_router(projects.router)
    app.include_router(jobs.router)
    app.include_router(clips.router)
    app.include_router(logos.router)
    app.include_router(publishing.router)
    app.include_router(settings.router)

    @app.get("/api/health")
    def healthcheck():
        return {"status": "ok", "app": cfg.APP_NAME, "version": cfg.APP_VERSION}

    return app


app = create_app()
