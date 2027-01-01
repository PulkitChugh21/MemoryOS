"""
MemoryOS Backend — Celery Background Worker (Phase 3)
Runs idempotent Self-Healing Memory sweeps and retries failed feedback alert emails.
Can be run directly via:
    celery -A app.worker worker --loglevel=info
    celery -A app.worker beat --loglevel=info
"""

import asyncio
import uuid

from celery import Celery
from celery.schedules import crontab
from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Project
from app.db.session import get_session_factory
from app.memory.self_healing import run_project_self_healing
from app.services.feedback_email import retry_failed_feedback_notifications

logger = get_logger("worker")


def _create_celery_app() -> Celery:
    settings = get_settings()
    broker = settings.celery_broker_url.strip() or "memory://"
    backend = broker if broker.startswith(("redis://", "rediss://")) else "cache+memory://"

    app = Celery("memoryos", broker=broker, backend=backend)
    app.conf.update(
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        beat_schedule={
            "nightly-self-healing-sweep": {
                "task": "memoryos.nightly_self_healing_sweep",
                "schedule": crontab(minute=0, hour=2),
            },
            "retry-failed-feedback-emails": {
                "task": "memoryos.retry_failed_feedback_emails",
                "schedule": crontab(minute="*/30"),
            },
        },
    )
    return app


celery_app = _create_celery_app()


def _run_async(coro):
    """Run an async coroutine inside a synchronous Celery worker context cleanly."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            new_loop = asyncio.new_event_loop()
            try:
                return new_loop.run_until_complete(coro)
            finally:
                new_loop.close()
        return loop.run_until_complete(coro)
    except RuntimeError:
        return asyncio.run(coro)


async def _sweep_all_active_projects() -> dict:
    factory = get_session_factory()
    async with factory() as db:
        res = await db.execute(
            select(Project.id).where(Project.status == "active").limit(200)
        )
        project_ids = [row[0] for row in res.all()]

    processed = 0
    total_conflicts = 0
    total_stale = 0
    total_consolidated = 0
    for pid in project_ids:
        try:
            summary = await run_project_self_healing(pid, force=True, use_llm_judge=True)
            processed += 1
            total_conflicts += int(summary.get("conflicts_detected", 0))
            total_stale += int(summary.get("facts_marked_stale", 0))
            total_consolidated += int(summary.get("episodes_consolidated", 0))
        except Exception as e:
            logger.warning("worker_project_sweep_failed", project_id=str(pid), error=str(e)[:150])

    return {
        "projects_processed": processed,
        "conflicts_detected": total_conflicts,
        "facts_marked_stale": total_stale,
        "episodes_consolidated": total_consolidated,
    }


async def _retry_failed_emails_async() -> dict:
    factory = get_session_factory()
    async with factory() as db:
        result = await retry_failed_feedback_notifications(db)
        await db.commit()
        return result


@celery_app.task(name="memoryos.self_heal_project", bind=True, max_retries=3)
def self_heal_project_task(self, project_id_str: str) -> dict:
    """Idempotent task to run staleness, conflict, and consolidation sweeps for one project."""
    try:
        pid = uuid.UUID(project_id_str)
        res = _run_async(run_project_self_healing(pid, force=False, use_llm_judge=True))
        return {
            "project_id": project_id_str,
            "conflicts_detected": res.get("conflicts_detected", 0),
            "facts_marked_stale": res.get("facts_marked_stale", 0),
            "episodes_consolidated": res.get("episodes_consolidated", 0),
        }
    except Exception as exc:
        logger.warning("celery_self_heal_error", project_id=project_id_str, error=str(exc)[:150])
        raise self.retry(exc=exc, countdown=30)


@celery_app.task(name="memoryos.nightly_self_healing_sweep")
def nightly_self_healing_sweep_task() -> dict:
    """Nightly sweep over active projects for staleness, conflicts, and >30d consolidation."""
    return _run_async(_sweep_all_active_projects())


@celery_app.task(name="memoryos.retry_failed_feedback_emails")
def retry_failed_feedback_emails_task() -> dict:
    """Periodic retry for saved feedback submissions whose email notification failed."""
    return _run_async(_retry_failed_emails_async())
