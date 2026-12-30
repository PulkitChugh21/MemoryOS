"""
MemoryOS Backend — Episodic Memory (Tier 1)
Read/write conversation turns to PostgreSQL.
Every query is scoped by project_id (Rules.md §2).
"""

import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_, distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import MemoryEpisode

logger = get_logger("memory.episodic")

_ATTACH_PREFIX = "[[MEMORYOS_FILES:"
_RECALLED_PREFIX = "[[MEMORYOS_RECALLED:"


def encode_assistant_with_recalled(
    message: str,
    recalled_projects: list[dict] | None,
) -> str:
    """Embed matched cross-project metadata cleanly inside assistant episode content."""
    if not recalled_projects:
        return message
    payload = [
        {
            "project_id": str(rp.get("project_id", "")),
            "project_name": str(rp.get("project_name", "")),
            "match_sources": list(rp.get("match_sources") or []),
            "snippet": str(rp.get("snippet", ""))[:160],
        }
        for rp in recalled_projects
        if rp.get("project_id") and rp.get("project_name")
    ]
    if not payload:
        return message
    meta_json = json.dumps(payload, separators=(",", ":"), default=str)
    clean_msg = (message or "").strip()
    return f"{_RECALLED_PREFIX}{meta_json}]]\n{clean_msg}" if clean_msg else f"{_RECALLED_PREFIX}{meta_json}]]"


def decode_assistant_recalled(raw_content: str) -> tuple[str, list[dict]]:
    """Extract (clean_text, recalled_projects_list) from an assistant episode string."""
    if not raw_content or not raw_content.startswith(_RECALLED_PREFIX):
        return raw_content, []
    header, sep, rest = raw_content.partition("\n")
    if not header.endswith("]]"):
        return raw_content, []
    meta_str = header[len(_RECALLED_PREFIX) : -2]
    try:
        parsed = json.loads(meta_str)
        if isinstance(parsed, list):
            valid = [
                rp for rp in parsed
                if isinstance(rp, dict) and rp.get("project_id") and rp.get("project_name")
            ]
            return (rest if sep else ""), valid
    except Exception:
        pass
    return raw_content, []


def encode_message_with_attachments(
    message: str,
    attachments: list[dict] | None,
) -> str:
    """Embed attachment metadata cleanly inside episode content for session persistence."""
    clean_msg = (message or "").strip()
    if not attachments:
        return message
    meta_json = json.dumps(attachments, separators=(",", ":"), default=str)
    if clean_msg:
        return f"{_ATTACH_PREFIX}{meta_json}]]\n{clean_msg}"
    return f"{_ATTACH_PREFIX}{meta_json}]]"


def decode_message_attachments(raw_content: str) -> tuple[str, list[dict]]:
    """Extract (clean_text, attachments_list) from an episode content string."""
    if not raw_content or not raw_content.startswith(_ATTACH_PREFIX):
        return raw_content, []
    header, sep, rest = raw_content.partition("\n")
    if not header.endswith("]]"):
        return raw_content, []
    meta_str = header[len(_ATTACH_PREFIX) : -2]
    try:
        parsed = json.loads(meta_str)
        if isinstance(parsed, list):
            valid = [a for a in parsed if isinstance(a, dict) and a.get("id") and a.get("filename")]
            return (rest if sep else ""), valid
    except Exception:
        pass
    return raw_content, []


def plain_episode_text(raw_content: str) -> str:
    """Return human-readable text without metadata tags for prompts, BM25, and previews."""
    text_without_recalled, _ = decode_assistant_recalled(raw_content)
    text, attachments = decode_message_attachments(text_without_recalled)
    if text and text.strip():
        return text
    if attachments:
        names = ", ".join(str(a.get("filename", "file")) for a in attachments)
        return f"Shared file(s): {names}"
    return ""


async def store_episode(
    db: AsyncSession,
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    role: str,
    content: str,
    embedding_id: Optional[str] = None,
    token_count: int = 0,
    confidence: float = 1.0,
) -> MemoryEpisode:
    """
    Store a single conversation turn in episodic memory.
    Both user messages and assistant responses are stored.
    """
    episode = MemoryEpisode(
        id=uuid.uuid4(),
        project_id=project_id,
        session_id=session_id,
        role=role,
        content=content,
        embedding_id=embedding_id,
        token_count=token_count,
        confidence=confidence,
        created_at=datetime.now(timezone.utc),
    )
    db.add(episode)
    await db.flush()

    logger.info(
        "episode_stored",
        project_id=str(project_id),
        session_id=str(session_id),
        role=role,
        token_count=token_count,
    )

    return episode


async def get_recent_episodes(
    db: AsyncSession,
    project_id: uuid.UUID,
    limit: int = 50,
    session_id: Optional[uuid.UUID] = None,
) -> list[MemoryEpisode]:
    """
    Retrieve recent conversation turns for a project.
    If session_id is provided, only returns turns from that session.
    Always scoped by project_id (Rules.md §2).
    """
    query = (
        select(MemoryEpisode)
        .where(MemoryEpisode.project_id == project_id)
        .order_by(MemoryEpisode.created_at.desc())
        .limit(limit)
    )

    if session_id:
        query = query.where(MemoryEpisode.session_id == session_id)

    result = await db.execute(query)
    episodes = list(result.scalars().all())

    # Return in chronological order (oldest first) for context building
    episodes.reverse()
    return episodes


async def get_session_history(
    db: AsyncSession,
    project_id: uuid.UUID,
    session_id: uuid.UUID,
) -> list[MemoryEpisode]:
    """Get all turns from a specific session, in chronological order."""
    query = (
        select(MemoryEpisode)
        .where(
            MemoryEpisode.project_id == project_id,
            MemoryEpisode.session_id == session_id,
        )
        .order_by(MemoryEpisode.created_at.asc())
    )

    result = await db.execute(query)
    return list(result.scalars().all())


async def list_sessions(
    db: AsyncSession,
    project_id: uuid.UUID,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[dict], int]:
    """
    List unique sessions for a project with metadata in a single SQL query.
    Returns: (sessions_list, total_count)
    """
    if limit == 0:
        count_query = (
            select(func.count(distinct(MemoryEpisode.session_id)))
            .where(MemoryEpisode.project_id == project_id)
        )
        total_result = await db.execute(count_query)
        return [], total_result.scalar() or 0

    ranked_user_msgs = (
        select(
            MemoryEpisode.session_id.label("session_id"),
            MemoryEpisode.content.label("content"),
            func.row_number()
            .over(
                partition_by=MemoryEpisode.session_id,
                order_by=MemoryEpisode.created_at.asc(),
            )
            .label("rn"),
        )
        .where(
            MemoryEpisode.project_id == project_id,
            MemoryEpisode.role == "user",
        )
        .subquery()
    )

    session_agg = (
        select(
            MemoryEpisode.session_id.label("session_id"),
            func.min(MemoryEpisode.created_at).label("started_at"),
            func.max(MemoryEpisode.created_at).label("last_activity"),
            func.count(MemoryEpisode.id).label("turn_count"),
            func.count().over().label("total_count"),
        )
        .where(MemoryEpisode.project_id == project_id)
        .group_by(MemoryEpisode.session_id)
        .order_by(func.max(MemoryEpisode.created_at).desc())
        .limit(limit)
        .offset(offset)
        .subquery()
    )

    query = (
        select(
            session_agg.c.session_id,
            session_agg.c.started_at,
            session_agg.c.last_activity,
            session_agg.c.turn_count,
            session_agg.c.total_count,
            ranked_user_msgs.c.content.label("first_message"),
        )
        .select_from(
            session_agg.outerjoin(
                ranked_user_msgs,
                and_(
                    session_agg.c.session_id == ranked_user_msgs.c.session_id,
                    ranked_user_msgs.c.rn == 1,
                ),
            )
        )
        .order_by(session_agg.c.last_activity.desc())
    )

    result = await db.execute(query)
    rows = result.all()

    if not rows:
        if offset > 0:
            count_query = (
                select(func.count(distinct(MemoryEpisode.session_id)))
                .where(MemoryEpisode.project_id == project_id)
            )
            total_result = await db.execute(count_query)
            return [], total_result.scalar() or 0
        return [], 0

    total = int(rows[0].total_count or len(rows))
    sessions = [
        {
            "session_id": str(row.session_id),
            "first_message": plain_episode_text(row.first_message or "")[:200],
            "started_at": row.started_at.isoformat(),
            "last_activity": row.last_activity.isoformat(),
            "turn_count": row.turn_count,
        }
        for row in rows
    ]

    return sessions, total


async def count_episodes(
    db: AsyncSession,
    project_id: uuid.UUID,
) -> int:
    """Count total episodes for a project."""
    query = (
        select(func.count(MemoryEpisode.id))
        .where(MemoryEpisode.project_id == project_id)
    )
    result = await db.execute(query)
    return result.scalar() or 0
