"""
MemoryOS Backend — Domain-Aware Staleness Detector (Phase 3)
Marks expired facts stale using domain TTL windows (code/tech 7d,
open questions 14d, decisions 30d, goals/preferences 90d, milestones 180d).
"""

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import MemoryFact
from app.memory.structured import DEFAULT_TTL_DAYS

logger = get_logger("memory.self_healing.staleness")


async def sweep_project_staleness(
    db: AsyncSession,
    project_id: uuid.UUID,
    now: datetime | None = None,
) -> int:
    """
    Inspect active facts for a project and mark facts past their domain TTL as stale.
    Idempotent across retries; always scoped by project_id.
    """
    ref_now = now or datetime.now(timezone.utc)
    result = await db.execute(
        select(MemoryFact).where(
            MemoryFact.project_id == project_id,
            MemoryFact.is_stale == False,  # noqa: E712
        )
    )
    facts = list(result.scalars().all())

    marked_count = 0
    for fact in facts:
        ttl_days = fact.ttl_days or DEFAULT_TTL_DAYS.get(fact.fact_type, 30)
        if ttl_days <= 0:
            continue
        last_touch = fact.updated_at or fact.created_at
        if last_touch.tzinfo is None:
            last_touch = last_touch.replace(tzinfo=timezone.utc)
        if ref_now - last_touch >= timedelta(days=ttl_days):
            fact.is_stale = True
            marked_count += 1

    if marked_count:
        await db.flush()
        logger.info(
            "staleness_sweep_marked",
            project_id=str(project_id),
            marked_count=marked_count,
        )

    return marked_count
