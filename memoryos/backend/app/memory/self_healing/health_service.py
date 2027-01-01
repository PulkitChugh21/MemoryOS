"""
MemoryOS Backend — Memory Health & Self-Healing Coordinator (Phase 3)
Computes Memory Health scores and runs idempotent self-healing sweeps
(staleness TTL, conflict detection, old episode consolidation, gap detection).
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import MemoryConflict, MemoryEpisode, MemoryFact, Project
from app.db.session import get_session_factory
from app.memory.self_healing.conflict_resolver import detect_project_conflicts
from app.memory.self_healing.consolidator import consolidate_project_episodes
from app.memory.self_healing.gap_detector import detect_project_gaps
from app.memory.self_healing.staleness_detector import sweep_project_staleness

logger = get_logger("memory.self_healing.health")


def _try_acquire_cooldown(project_id: uuid.UUID, cooldown_seconds: int) -> bool:
    """
    Use Upstash Redis REST cooldown key when configured to prevent rapid duplicate
    background self-healing runs. Returns True if scan should proceed.
    """
    settings = get_settings()
    if not settings.upstash_redis_rest_url or not settings.upstash_redis_rest_token:
        return True
    try:
        from upstash_redis import Redis

        client = Redis(
            url=settings.upstash_redis_rest_url,
            token=settings.upstash_redis_rest_token,
        )
        key = f"self_heal_cooldown:{project_id}"
        acquired = client.set(key, "1", ex=max(10, cooldown_seconds), nx=True)
        return bool(acquired)
    except Exception as e:
        logger.warning("self_heal_cooldown_redis_error", error=str(e)[:120])
        return True


async def compute_project_health(
    db: AsyncSession,
    project_id: uuid.UUID,
) -> dict:
    """Compute live Memory Health metrics and proactive knowledge gaps for one project."""
    facts_res = await db.execute(
        select(MemoryFact).where(MemoryFact.project_id == project_id)
    )
    facts = list(facts_res.scalars().all())
    total_facts = len(facts)
    fresh_facts = sum(1 for f in facts if not f.is_stale)
    stale_facts = total_facts - fresh_facts

    conflicts_res = await db.execute(
        select(func.count(MemoryConflict.id)).where(
            MemoryConflict.project_id == project_id,
            MemoryConflict.status == "unresolved",
        )
    )
    unresolved_conflicts = int(conflicts_res.scalar() or 0)

    ep_total_res = await db.execute(
        select(func.count(MemoryEpisode.id)).where(MemoryEpisode.project_id == project_id)
    )
    total_episodes = int(ep_total_res.scalar() or 0)

    ep_comp_res = await db.execute(
        select(func.count(MemoryEpisode.id)).where(
            MemoryEpisode.project_id == project_id,
            MemoryEpisode.is_compressed == True,  # noqa: E712
        )
    )
    compressed_episodes = int(ep_comp_res.scalar() or 0)

    freshness_percentage = (
        100 if total_facts == 0 else round((fresh_facts / total_facts) * 100)
    )

    active_types = {f.fact_type for f in facts if not f.is_stale}
    core_categories = {"tech_stack", "decision", "goal", "entity", "preference", "milestone"}
    category_ratio = len(active_types & core_categories) / 4.0  # 4+ distinct categories = 100% breadth
    if total_facts == 0 and total_episodes == 0:
        coverage_score = 0
        health_score = 100
    else:
        fact_density = min(1.0, fresh_facts / 6.0)
        ep_factor = 0.2 if total_episodes > 0 else 0.0
        coverage_score = min(100, round((min(1.0, category_ratio) * 0.5 + fact_density * 0.3 + ep_factor) * 100))
        penalty = min(40, unresolved_conflicts * 15) + min(20, stale_facts * 4)
        raw_health = round(freshness_percentage * 0.55 + coverage_score * 0.45)
        health_score = max(0, min(100, raw_health - penalty))

    gaps = detect_project_gaps(
        facts=facts,
        total_episodes=total_episodes,
        unresolved_conflicts=unresolved_conflicts,
    )

    return {
        "project_id": project_id,
        "health_score": health_score,
        "coverage_score": coverage_score,
        "freshness_percentage": freshness_percentage,
        "total_facts": total_facts,
        "fresh_facts": fresh_facts,
        "stale_facts": stale_facts,
        "unresolved_conflicts": unresolved_conflicts,
        "total_episodes": total_episodes,
        "compressed_episodes": compressed_episodes,
        "knowledge_gaps": gaps,
        "last_checked_at": datetime.now(timezone.utc),
    }


async def run_project_self_healing(
    project_id: uuid.UUID,
    force: bool = True,
    use_llm_judge: bool = True,
) -> dict:
    """
    Execute a full idempotent self-healing pass for a project in a short DB session.
    Safe for both Celery tasks, manual UI triggers, and background post-chat runs.
    """
    settings = get_settings()
    if not force and not _try_acquire_cooldown(project_id, settings.self_healing_auto_scan_cooldown_seconds):
        return {
            "project_id": project_id,
            "skipped": True,
            "conflicts_detected": 0,
            "facts_marked_stale": 0,
            "episodes_consolidated": 0,
            "gaps_found": 0,
            "health": None,
        }

    factory = get_session_factory()
    async with factory() as db:
        proj_res = await db.execute(
            select(Project.id).where(Project.id == project_id, Project.status != "deleted")
        )
        if not proj_res.scalar_one_or_none():
            raise ValueError("Project not found or deleted.")

        facts_marked_stale = await sweep_project_staleness(db, project_id)
        conflicts_detected = await detect_project_conflicts(db, project_id, use_llm_judge=use_llm_judge)
        episodes_consolidated = await consolidate_project_episodes(
            db,
            project_id,
            older_than_days=settings.episode_consolidation_days,
        )
        await db.commit()

        health = await compute_project_health(db, project_id)
        logger.info(
            "self_healing_run_complete",
            project_id=str(project_id),
            stale=facts_marked_stale,
            conflicts=conflicts_detected,
            consolidated=episodes_consolidated,
            health_score=health["health_score"],
        )
        return {
            "project_id": project_id,
            "skipped": False,
            "conflicts_detected": conflicts_detected,
            "facts_marked_stale": facts_marked_stale,
            "episodes_consolidated": episodes_consolidated,
            "gaps_found": len(health["knowledge_gaps"]),
            "health": health,
        }
