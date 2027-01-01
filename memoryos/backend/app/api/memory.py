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
from app.db.models import MemoryConflict, MemoryEpisode, MemoryFact, Project, ProjectFile
from app.db.session import get_db, run_readonly
from app.memory.episodic import (
    count_episodes,
    decode_assistant_recalled,
    decode_message_attachments,
    get_recent_episodes,
    get_session_history,
    list_sessions,
)
from app.memory.self_healing import (
    compute_project_health,
    list_project_conflicts,
    resolve_conflict,
    run_project_self_healing,
)
from app.memory.semantic import get_collection_info
from app.memory.structured import count_facts, get_fact_by_id, get_facts, update_fact
from app.schemas import (
    ChatFileAttachment,
    ConflictFactSummary,
    ConflictListResponse,
    ConflictResponse,
    ConflictResolveRequest,
    CrossProjectMatch,
    EpisodeListResponse,
    EpisodeResponse,
    FactListResponse,
    FactResponse,
    MemoryHealthResponse,
    ProjectResponse,
    SelfHealRunResponse,
    SessionListResponse,
    TimelineEvent,
    TimelineResponse,
)

router = APIRouter(prefix="/memory", tags=["Memory"])


async def _serialize_episodes(
    db: AsyncSession,
    project_id: uuid.UUID,
    episodes: list,
) -> list[EpisodeResponse]:
    """Decode inline attachment and cross-project recall markers and sync active resources."""
    decoded = []
    for ep in episodes:
        body_no_rec, raw_recalled = decode_assistant_recalled(ep.content)
        clean_text, raw_atts = decode_message_attachments(body_no_rec)
        decoded.append((ep, clean_text, raw_atts, raw_recalled))

    has_any_attachments = any(atts for _, _, atts, _ in decoded)
    recalled_proj_ids = []
    for _, _, _, recs in decoded:
        for rec in recs:
            try:
                recalled_proj_ids.append(uuid.UUID(str(rec.get("project_id", ""))))
            except Exception:
                pass

    active_by_id: dict[str, ProjectFile] = {}
    active_by_name: dict[str, ProjectFile] = {}
    if has_any_attachments:
        res = await db.execute(
            select(ProjectFile).where(
                ProjectFile.project_id == project_id,
                ProjectFile.is_current == True,  # noqa: E712
            )
        )
        for pf in res.scalars().all():
            active_by_id[str(pf.id)] = pf
            active_by_name[pf.filename] = pf

    active_projects: dict[str, Project] = {}
    if recalled_proj_ids:
        proj_res = await db.execute(
            select(Project).where(
                Project.id.in_(list(set(recalled_proj_ids))),
                Project.status != "deleted",
            )
        )
        for p in proj_res.scalars().all():
            active_projects[str(p.id)] = p

    responses: list[EpisodeResponse] = []
    for ep, clean_text, raw_atts, raw_recalled in decoded:
        synced_atts: list[ChatFileAttachment] = []
        for att in raw_atts:
            att_id = str(att.get("id", ""))
            fname = str(att.get("filename", ""))
            pf = active_by_id.get(att_id) or active_by_name.get(fname)
            if pf is None:
                continue  # File was deleted — omit from active session attachments
            synced_atts.append(
                ChatFileAttachment(
                    id=pf.id,
                    filename=pf.filename,
                    size_bytes=pf.size_bytes,
                    version=pf.version,
                    chunk_count=pf.chunk_count,
                    facts_extracted=int(att.get("facts_extracted", 0)),
                    mime_type=pf.mime_type,
                )
            )

        synced_recalled: list[CrossProjectMatch] = []
        for rec in raw_recalled:
            rpid = str(rec.get("project_id", ""))
            live_proj = active_projects.get(rpid)
            if live_proj is None:
                continue  # Project deleted or unavailable
            synced_recalled.append(
                CrossProjectMatch(
                    project_id=live_proj.id,
                    project_name=live_proj.name,
                    match_sources=list(rec.get("match_sources") or []),
                    snippet=str(rec.get("snippet", "")),
                )
            )

        responses.append(
            EpisodeResponse(
                id=ep.id,
                session_id=ep.session_id,
                role=ep.role,
                content=clean_text,
                confidence=ep.confidence,
                token_count=ep.token_count,
                created_at=ep.created_at,
                attachments=synced_atts,
                recalled_projects=synced_recalled,
            )
        )
    return responses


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
        select(func.count(MemoryConflict.id))
        .where(MemoryConflict.project_id == project_id, MemoryConflict.status == "unresolved")
        .scalar_subquery()
        .label("unresolved_conflicts"),
        select(func.count(MemoryFact.id))
        .where(MemoryFact.project_id == project_id, MemoryFact.is_stale == True)  # noqa: E712
        .scalar_subquery()
        .label("stale_facts"),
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
        serialized = await _serialize_episodes(db, project_id, episodes)
        return serialized, total

    serialized, total = await run_readonly(_fetch)
    return EpisodeListResponse(episodes=serialized, total=total)


@router.get("/{project_id}/sessions", response_model=SessionListResponse)
async def get_sessions(
    project_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user_id: str = Depends(get_current_user_id),
):
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        return await list_sessions(db, project_id, limit=limit, offset=offset)

    sessions, total = await run_readonly(_fetch)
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
        episodes = await get_session_history(db, project_id, session_id)
        return await _serialize_episodes(db, project_id, episodes)

    serialized = await run_readonly(_fetch)
    return EpisodeListResponse(episodes=serialized, total=len(serialized))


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
    Uses a single pooled read session to verify ownership and gather selected feeds.
    """
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession) -> list[TimelineEvent]:
        await _get_user_project(db, project_id, user_id)
        events: list[TimelineEvent] = []

        if not event_type or event_type == "conversation":
            sessions, _ = await list_sessions(db, project_id, limit=limit)
            for s in sessions:
                events.append(TimelineEvent(
                    event_type="conversation",
                    event_id=uuid.UUID(s["session_id"]),
                    title=s["first_message"][:100] if s["first_message"] else "New conversation",
                    description=f"{s['turn_count']} messages",
                    timestamp=datetime.fromisoformat(s["started_at"]),
                    metadata={"turn_count": s["turn_count"], "session_id": s["session_id"]},
                ))

        if not event_type or event_type in ("file_upload", "file_update"):
            file_res = await db.execute(
                select(ProjectFile)
                .where(ProjectFile.project_id == project_id)
                .order_by(ProjectFile.uploaded_at.desc())
                .limit(limit)
            )
            for f in file_res.scalars().all():
                events.append(TimelineEvent(
                    event_type="file_update" if f.version > 1 else "file_upload",
                    event_id=f.id,
                    title=f"{'Updated' if f.version > 1 else 'Uploaded'}: {f.filename}",
                    description=f.diff_summary or f"v{f.version} — {f.size_bytes} bytes, {f.chunk_count} chunks",
                    timestamp=f.uploaded_at,
                    metadata={"filename": f.filename, "version": f.version, "size_bytes": f.size_bytes},
                ))

        if not event_type or event_type == "fact_extracted":
            fact_res = await db.execute(
                select(MemoryFact)
                .where(MemoryFact.project_id == project_id)
                .order_by(MemoryFact.created_at.desc())
                .limit(limit)
            )
            for fact in fact_res.scalars().all():
                events.append(TimelineEvent(
                    event_type="fact_extracted",
                    event_id=fact.id,
                    title=f"[{fact.fact_type}] {fact.key}",
                    description=fact.value[:200],
                    timestamp=fact.created_at,
                    metadata={"fact_type": fact.fact_type, "confidence": fact.confidence, "source": fact.source},
                ))

        events.sort(key=lambda e: e.timestamp, reverse=True)
        return events[:limit]

    events = await run_readonly(_fetch)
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
    recent facts, and recent sessions in one pooled DB session in parallel with Qdrant stats.
    """
    async def _fetch_db_bundle(db: AsyncSession):
        row = await _fetch_project_and_counts(db, project_id, user_id)
        facts = await get_facts(db, project_id, limit=20)
        sessions, total_sessions = await list_sessions(db, project_id, limit=20)
        return row, facts, sessions, total_sessions

    (row, facts, sessions, total_sessions), vector_info = await asyncio.gather(
        run_readonly(_fetch_db_bundle),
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
        "health_summary": {
            "unresolved_conflicts": int(row.unresolved_conflicts or 0),
            "stale_facts": int(row.stale_facts or 0),
        },
    }


# ===========================
# Self-Healing Memory Endpoints (Phase 3)
# ===========================

def _serialize_conflict(c: MemoryConflict) -> ConflictResponse:
    return ConflictResponse(
        id=c.id,
        project_id=c.project_id,
        conflict_type=c.conflict_type,
        description=c.description,
        resolution=c.resolution,
        status=c.status,
        detected_at=c.detected_at,
        resolved_at=c.resolved_at,
        fact_a=ConflictFactSummary.model_validate(c.fact_a) if c.fact_a else None,
        fact_b=ConflictFactSummary.model_validate(c.fact_b) if c.fact_b else None,
    )


@router.get("/{project_id}/health", response_model=MemoryHealthResponse)
async def get_memory_health(
    project_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
):
    """Get live Phase 3 Memory Health scores, freshness, conflicts, and gaps."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        return await compute_project_health(db, project_id)

    health_data = await run_readonly(_fetch)
    return MemoryHealthResponse(**health_data)


@router.post("/{project_id}/self-heal", response_model=SelfHealRunResponse)
async def trigger_self_healing(
    project_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
):
    """Trigger an immediate Phase 3 self-healing scan for the project."""
    from app.api.projects import _get_user_project

    await run_readonly(lambda db: _get_user_project(db, project_id, user_id))
    result = await run_project_self_healing(project_id, force=True, use_llm_judge=True)
    return SelfHealRunResponse(
        project_id=project_id,
        conflicts_detected=int(result["conflicts_detected"]),
        facts_marked_stale=int(result["facts_marked_stale"]),
        episodes_consolidated=int(result["episodes_consolidated"]),
        gaps_found=int(result["gaps_found"]),
        health=MemoryHealthResponse(**result["health"]),
    )


@router.get("/{project_id}/conflicts", response_model=ConflictListResponse)
async def get_project_conflicts(
    project_id: uuid.UUID,
    status_filter: str = Query(default="unresolved"),
    user_id: str = Depends(get_current_user_id),
):
    """List detected memory conflicts for a project."""
    from app.api.projects import _get_user_project

    async def _fetch(db: AsyncSession):
        await _get_user_project(db, project_id, user_id)
        return await list_project_conflicts(db, project_id, status_filter=status_filter)

    rows = await run_readonly(_fetch)
    serialized = [_serialize_conflict(c) for c in rows]
    return ConflictListResponse(conflicts=serialized, total=len(serialized))


@router.post("/{project_id}/conflicts/{conflict_id}/resolve", response_model=ConflictResponse)
async def resolve_project_conflict(
    project_id: uuid.UUID,
    conflict_id: uuid.UUID,
    payload: ConflictResolveRequest,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Resolve a flagged memory conflict (keep_a, keep_b, update, or dismiss)."""
    from app.api.projects import _get_user_project

    await _get_user_project(db, project_id, user_id)
    updated = await resolve_conflict(
        db=db,
        project_id=project_id,
        conflict_id=conflict_id,
        action=payload.action,
        merged_value=payload.merged_value,
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": {
                    "code": "CONFLICT_NOT_FOUND",
                    "message": "Memory conflict not found.",
                    "details": {},
                }
            },
        )
    return _serialize_conflict(updated)


@router.post("/{project_id}/facts/{fact_id}/restore", response_model=FactResponse)
async def restore_stale_fact(
    project_id: uuid.UUID,
    fact_id: uuid.UUID,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Mark a stale fact fresh again and reset its updated_at timestamp."""
    from app.api.projects import _get_user_project

    await _get_user_project(db, project_id, user_id)
    restored = await update_fact(db=db, project_id=project_id, fact_id=fact_id, is_stale=False)
    if not restored:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"error": {"code": "FACT_NOT_FOUND", "message": "Fact not found.", "details": {}}},
        )
    return FactResponse.model_validate(restored)
