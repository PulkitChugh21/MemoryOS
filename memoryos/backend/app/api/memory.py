"""
MemoryOS Backend — Memory API Routes
Phase 1: Episodic memory (conversation history, sessions).
Phase 2: Structured facts + timeline + workspace overview.
"""

import asyncio
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import distinct, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user_id
from app.db.models import MemoryEpisode, MemoryFact, Project, ProjectFile
from app.db.session import run_readonly
from app.memory.episodic import (
    count_episodes,
    get_recent_episodes,
    get_session_history,
    list_sessions,
)
from app.memory.semantic import get_collection_info
from app.memory.structured import count_facts, get_fact_by_id, get_facts
from app.schemas import (
    EpisodeListResponse,
    EpisodeResponse,
    FactListResponse,
    FactResponse,
    ProjectResponse,
    SessionListResponse,
    TimelineEvent,
    TimelineResponse,
)

router = APIRouter(prefix="/memory", tags=["Memory"])


async def _fetch_project_and_counts(
    db: AsyncSession, project_id: uuid.UUID, user_id: str
):
    """Fetch project row + all memory table counts in ONE SQL round trip."""
    uid = uuid.UUID(user_id)
    stmt = select(
        Project,
        select(func.count(MemoryEpisode.id))
        .where(MemoryEpisode.project_id == project_id)
        .scalar_subquery()
        .label("total_episodes"),
        select(func.count(distinct(MemoryEpisode.session_id)))
        .where(MemoryEpisode.project_id == project_id)
        .scalar_subquery()
        .label("total_sessions"),
        select(func.count(MemoryFact.id))
        .where(MemoryFact.project_id == project_id, MemoryFact.is_stale == False)  # noqa: E712
        .scalar_subquery()
        .label("total_facts"),
        select(func.count(ProjectFile.id))
        .where(ProjectFile.project_id == project_id, ProjectFile.is_current == True)  # noqa: E712
        .scalar_subquery()
        .label("total_files"),
    ).where(
        Project.id == project_id,
        Project.owner_id == uid,
        Project.status != "deleted",
    )
    result = await db.execute(stmt)
    row = result.first()
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": {
                    "code": "PROJECT_NOT_FOUND",
                    "message": "Project not found or access denied.",
                    "details": {},
                }
            },
        )
    return row


@router.get("/{project_id}/episodes", response_model=EpisodeListResponse)
async def get_episodes(
    project_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    session_id: uuid.UUID | None = None,
    user_id: str = Depends(get_current_user_id),
):
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        episodes = await get_recent_episodes(db, project_id, limit=limit, session_id=session_id)
        if session_id is None and len(episodes) < limit:
            total = len(episodes)
        else:
            total = await count_episodes(db, project_id)
        return episodes, total

    episodes, total = await run_readonly(_fetch)
    return EpisodeListResponse(
        episodes=[EpisodeResponse.model_validate(ep) for ep in episodes], total=total
    )


@router.get("/{project_id}/sessions", response_model=SessionListResponse)
async def get_sessions(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user_id: str = Depends(get_current_user_id),
):
    from app.api.projects import _get_user_project

    _, (sessions, total) = await asyncio.gather(
        run_readonly(lambda db: _get_user_project(db, project_id, user_id)),
        run_readonly(lambda db: list_sessions(db, project_id, limit=limit, offset=offset)),
    )
    return SessionListResponse(sessions=sessions, total=total)


@router.get("/{project_id}/sessions/{session_id}", response_model=EpisodeListResponse)
async def get_session_detail(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
):
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        return await get_session_history(db, project_id, session_id)

    episodes = await run_readonly(_fetch)
    return EpisodeListResponse(
        episodes=[EpisodeResponse.model_validate(ep) for ep in episodes], total=len(episodes)
    )


# ===========================
# Facts Endpoints (Phase 2)
# ===========================

@router.get("/{project_id}/facts", response_model=FactListResponse)
async def get_project_facts(
    project_id: uuid.UUID,
    fact_type: str | None = Query(default=None),
    include_stale: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    user_id: str = Depends(get_current_user_id),
):
    """List all structured facts for a project, optionally filtered by type."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        facts = await get_facts(
            db, project_id, fact_type=fact_type, include_stale=include_stale, limit=limit
        )
        if fact_type is None and len(facts) < limit:
            total = len(facts)
        else:
            total = await count_facts(db, project_id, include_stale=include_stale)
        return facts, total

    facts, total = await run_readonly(_fetch)
    return FactListResponse(
        facts=[FactResponse.model_validate(f) for f in facts], total=total
    )


@router.get("/{project_id}/facts/{fact_id}", response_model=FactResponse)
async def get_fact(
    project_id: uuid.UUID,
    fact_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
):
    """Get a specific fact by ID."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        return await get_fact_by_id(db, project_id, fact_id)

    fact = await run_readonly(_fetch)
    if not fact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FACT_NOT_FOUND", "message": "Fact not found.", "details": {}}},
        )
    return FactResponse.model_validate(fact)


# ===========================
# Timeline Endpoint (Phase 2)
# ===========================

@router.get("/{project_id}/timeline", response_model=TimelineResponse)
async def get_timeline(
    project_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    event_type: str | None = Query(default=None),
    user_id: str = Depends(get_current_user_id),
):
    """
    Get combined timeline events for a project.
    Runs project validation and selected feeds concurrently over the fast read pool.
    """
    from app.api.projects import _get_user_project

    async def _fetch_sessions() -> list[TimelineEvent]:
        sessions, _ = await run_readonly(lambda db: list_sessions(db, project_id, limit=limit))
        return [
            TimelineEvent(
                event_type="conversation",
                event_id=uuid.UUID(s["session_id"]),
                title=s["first_message"][:100] if s["first_message"] else "New conversation",
                description=f"{s['turn_count']} messages",
                timestamp=datetime.fromisoformat(s["started_at"]),
                metadata={"turn_count": s["turn_count"], "session_id": s["session_id"]},
            )
            for s in sessions
        ]

    async def _fetch_files() -> list[TimelineEvent]:
        async def _q(db: AsyncSession):
            res = await db.execute(
                select(ProjectFile)
                .where(ProjectFile.project_id == project_id)
                .order_by(ProjectFile.uploaded_at.desc())
                .limit(limit)
            )
            return list(res.scalars().all())

        rows = await run_readonly(_q)
        return [
            TimelineEvent(
                event_type="file_update" if f.version > 1 else "file_upload",
                event_id=f.id,
                title=f"{'Updated' if f.version > 1 else 'Uploaded'}: {f.filename}",
                description=f.diff_summary or f"v{f.version} — {f.size_bytes} bytes, {f.chunk_count} chunks",
                timestamp=f.uploaded_at,
                metadata={"filename": f.filename, "version": f.version, "size_bytes": f.size_bytes},
            )
            for f in rows
        ]

    async def _fetch_facts() -> list[TimelineEvent]:
        async def _q(db: AsyncSession):
            res = await db.execute(
                select(MemoryFact)
                .where(MemoryFact.project_id == project_id)
                .order_by(MemoryFact.created_at.desc())
                .limit(limit)
            )
            return list(res.scalars().all())

        rows = await run_readonly(_q)
        return [
            TimelineEvent(
                event_type="fact_extracted",
                event_id=fact.id,
                title=f"[{fact.fact_type}] {fact.key}",
                description=fact.value[:200],
                timestamp=fact.created_at,
                metadata={"fact_type": fact.fact_type, "confidence": fact.confidence, "source": fact.source},
            )
            for fact in rows
        ]

    tasks = [run_readonly(lambda db: _get_user_project(db, project_id, user_id))]
    if not event_type or event_type == "conversation":
        tasks.append(_fetch_sessions())
    if not event_type or event_type in ("file_upload", "file_update"):
        tasks.append(_fetch_files())
    if not event_type or event_type == "fact_extracted":
        tasks.append(_fetch_facts())

    results = await asyncio.gather(*tasks)
    events: list[TimelineEvent] = []
    for batch in results[1:]:
        events.extend(batch)

    events.sort(key=lambda e: e.timestamp, reverse=True)
    events = events[:limit]

    return TimelineResponse(events=events, total=len(events))


# ===========================
# Stats & Overview Endpoints
# ===========================

@router.get("/{project_id}/stats")
async def get_memory_stats(
    project_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
):
    """Memory stats including episodic, semantic, structured, and file counts in 1 parallel round trip."""
    row, vector_info = await asyncio.gather(
        run_readonly(lambda db: _fetch_project_and_counts(db, project_id, user_id)),
        get_collection_info(project_id),
    )

    return {
        "project_id": str(project_id),
        "episodic": {
            "total_episodes": int(row.total_episodes or 0),
            "total_sessions": int(row.total_sessions or 0),
        },
        "semantic": vector_info or {"status": "no_collection"},
        "structured": {"total_facts": int(row.total_facts or 0)},
        "files": {"total_files": int(row.total_files or 0)},
    }


@router.get("/{project_id}/overview")
async def get_workspace_overview(
    project_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
):
    """
    Combined workspace loader for ChatPage: fetches project metadata, memory stats,
    recent facts, and recent sessions in parallel in a single HTTP request.
    """
    row, facts, (sessions, total_sessions), vector_info = await asyncio.gather(
        run_readonly(lambda db: _fetch_project_and_counts(db, project_id, user_id)),
        run_readonly(lambda db: get_facts(db, project_id, limit=20)),
        run_readonly(lambda db: list_sessions(db, project_id, limit=20)),
        get_collection_info(project_id),
    )

    total_facts = int(row.total_facts or 0)
    return {
        "project": ProjectResponse.model_validate(row[0]),
        "stats": {
            "project_id": str(project_id),
            "episodic": {
                "total_episodes": int(row.total_episodes or 0),
                "total_sessions": int(row.total_sessions or 0),
            },
            "semantic": vector_info or {"status": "no_collection"},
            "structured": {"total_facts": total_facts},
            "files": {"total_files": int(row.total_files or 0)},
        },
        "facts": FactListResponse(
            facts=[FactResponse.model_validate(f) for f in facts],
            total=total_facts,
        ),
        "sessions": SessionListResponse(sessions=sessions, total=total_sessions),
    }
