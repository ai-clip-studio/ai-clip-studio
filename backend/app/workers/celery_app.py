from __future__ import annotations

from celery import Celery

from app.core.config import get_settings


settings = get_settings()

celery_app = Celery(
    "ai_clip_studio",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
)


@celery_app.task(name="ai_clip_studio.process_clip_job", bind=True)
def process_clip_job_task(self, job_id: int) -> dict:
    from app.workers.job_runner import execute_processing_job

    execute_processing_job(job_id)
    return {"job_id": job_id, "status": "done"}
