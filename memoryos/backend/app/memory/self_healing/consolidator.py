"""
MemoryOS Backend — Memory Consolidator (Phase 3)
Compresses older raw conversation episodes (>30 days by default) into dense summaries
so episodic memory stays compact without deleting chronological records.
"""

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import MemoryEpisode
from app.llm.gemini_client import generate_fast_response
from app.memory.episodic import plain_episode_text

logger = get_logger("memory.self_healing.consolidator")


async def _summarize_session_turns(turns: list[MemoryEpisode]) -> str:
    """Summarize a group of old episodes using Gemini with a deterministic offline fallback."""
    transcript_lines = []
    for ep in turns:
        text = plain_episode_text(ep.content)
        if text:
            transcript_lines.append(f"{ep.role}: {text[:350]}")

    transcript = "\n".join(transcript_lines[:20])
    if not transcript:
        return "Empty conversation turns archived."

    prompt = (
        "Summarize the following archived project conversation turns into 2-3 concise "
        "factual sentences preserving key technical choices, files, or conclusions:\n\n"
        f"{transcript}"
    )
    try:
        summary = await generate_fast_response(prompt=prompt, max_output_tokens=256, temperature=0.1)
        cleaned = (summary or "").strip()
        if cleaned:
            return cleaned[:1200]
    except Exception as e:
        logger.warning("consolidator_llm_fallback", error=str(e)[:150])

    # Fallback deterministic summary if Gemini is offline or rate-limited
    preview = " | ".join(transcript_lines[:3])
    return f"Archived session summary ({len(turns)} turns): {preview[:400]}"


async def consolidate_project_episodes(
    db: AsyncSession,
    project_id: uuid.UUID,
    older_than_days: int = 30,
    max_sessions: int = 5,
) -> int:
    """
    Compress uncompressed episodes older than `older_than_days` grouped by session_id.
    Sets `summary` and `is_compressed = True` cleanly.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=older_than_days)
    result = await db.execute(
        select(MemoryEpisode)
        .where(
            MemoryEpisode.project_id == project_id,
            MemoryEpisode.is_compressed == False,  # noqa: E712
            MemoryEpisode.created_at < cutoff,
        )
        .order_by(MemoryEpisode.created_at.asc())
        .limit(200)
    )
    old_episodes = list(result.scalars().all())
    if not old_episodes:
        return 0

    by_session: dict[uuid.UUID, list[MemoryEpisode]] = defaultdict(list)
    for ep in old_episodes:
        by_session[ep.session_id].append(ep)

    compressed_count = 0
    for session_eps in list(by_session.values())[:max_sessions]:
        summary = await _summarize_session_turns(session_eps)
        for idx, ep in enumerate(session_eps):
            ep.summary = summary if idx == 0 else "Consolidated into session summary."
            ep.is_compressed = True
            compressed_count += 1

    if compressed_count:
        await db.flush()
        logger.info(
            "episodes_consolidated",
            project_id=str(project_id),
            compressed_count=compressed_count,
        )

    return compressed_count
