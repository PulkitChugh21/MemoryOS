"""
MemoryOS Backend — Chat API Routes
/chat/{project_id} — the core loop (Architecture.md §2.1).
Supports both SSE streaming and non-streaming responses.

Phase 2 upgrades:
- Hybrid retrieval (semantic + BM25 via RRF fusion)
- Structured facts included in prompt
- Fact extraction after each turn (non-blocking)

Key design: DB sessions are opened/closed in short bursts around each
DB operation, NOT held open across slow Gemini API calls. Supabase
free-tier drops idle connections after ~10s, so we never hold a
session during embedding/LLM calls.
"""

import asyncio
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select, update
from sse_starlette.sse import EventSourceResponse

from app.core.logging import get_logger
from app.core.security import get_current_user_id
from app.db.models import MemoryEpisode, Project
from app.db.session import get_session_factory, run_readonly
from app.llm.embeddings import generate_embedding, generate_query_embedding
from app.llm.gemini_client import generate_response, generate_response_stream
from app.llm.prompt_builder import build_prompt
from app.memory.episodic import (
    encode_assistant_with_recalled,
    encode_message_with_attachments,
    get_recent_episodes,
    plain_episode_text,
    store_episode,
)
from app.memory.project_search import (
    analyze_cross_project_intent,
    retrieve_cross_project_context,
)
from app.memory.retrieval import retrieve_context
from app.memory.self_healing import build_chat_gap_hint, run_project_self_healing
from app.memory.semantic import scroll_file_chunks, upsert_embeddings_batch
from app.memory.structured import get_all_facts_text, store_facts_batch
from app.schemas import ChatMessage, ChatResponse, CrossProjectMatch, ErrorResponse

logger = get_logger("api.chat")
router = APIRouter(prefix="/chat", tags=["Chat"])

_background_tasks_refs: set[asyncio.Task] = set()

_BROAD_DUMP_REFUSAL = (
    "To keep workspace memory scoped to what you search for, I don't return all memories "
    "across every project in your account at once. Please search by a specific keyword, "
    "technology (such as **Python**, **PostgreSQL**, or **React**), file name, or project topic, "
    "and I'll pull details only for matching projects."
)


async def _prepare_chat_inputs(
    project_id: uuid.UUID,
    user_id: str,
    session_id: uuid.UUID,
    message: str,
    raw_user_text: str | None = None,
):
    """
    Run project verification, episode/fact loads, query embedding, and Qdrant
    file-chunk scroll concurrently in a single parallel phase.
    When the user asks to recall or search details from another project in their
    account, resolves ONLY projects matching their searched terms.
    """
    from app.api.projects import _get_user_project

    async def _fetch_db_bundle(db):
        proj = await _get_user_project(db, project_id, user_id)
        eps = await get_recent_episodes(db, project_id, limit=200)
        facts = await get_all_facts_text(db, project_id, limit=200)
        return proj, eps, facts

    (project, all_episodes, all_fact_docs), query_embedding, file_chunks = await asyncio.gather(
        run_readonly(_fetch_db_bundle),
        generate_query_embedding(message),
        scroll_file_chunks(project_id, limit=200),
    )

    session_episodes = [ep for ep in all_episodes if ep.session_id == session_id]
    if len(session_episodes) < 20 and len(all_episodes) == 200:
        session_episodes = await run_readonly(
            lambda db: get_recent_episodes(db, project_id, limit=20, session_id=session_id)
        )
    recent_history = [
        {"role": ep.role, "content": plain_episode_text(ep.content)}
        for ep in session_episodes[-20:]
    ]

    episode_docs = [
        {
            "id": str(ep.id),
            "content": plain_episode_text(ep.content),
            "source_type": "conversation",
            "role": ep.role,
            "created_at": ep.created_at.isoformat() if ep.created_at else "",
        }
        for ep in all_episodes
        if plain_episode_text(ep.content)
    ]

    structured_facts = all_fact_docs[:30]
    preloaded_docs = episode_docs + all_fact_docs + file_chunks

    retrieved_chunks = await retrieve_context(
        project_id=project_id,
        query_vector=query_embedding,
        query_text=message,
        preloaded_docs=preloaded_docs,
    )

    cross_query = (raw_user_text if raw_user_text is not None else message).strip()
    should_cross, cross_terms, explicit_cross = analyze_cross_project_intent(
        cross_query,
        retrieved_chunks,
        structured_facts,
    )

    cross_project_sections: list[dict] = []
    recalled_projects: list[dict] = []
    cross_project_note: Optional[str] = None
    blocked_broad_dump = bool(should_cross and explicit_cross and not cross_terms)

    if should_cross:
        if blocked_broad_dump:
            cross_project_note = _BROAD_DUMP_REFUSAL
        elif cross_terms:
            cross_project_sections, recalled_projects = await run_readonly(
                lambda db: retrieve_cross_project_context(
                    db=db,
                    user_id=user_id,
                    current_project_id=project_id,
                    query=cross_query,
                    terms=cross_terms,
                    query_vector=query_embedding,
                )
            )
            if not cross_project_sections and explicit_cross:
                cross_project_note = (
                    f"Searched the user's other projects for ({', '.join(cross_terms)}), "
                    "and found 0 matching projects. Tell the user clearly that no other project matched those search terms."
                )

    project_context = ""
    if project.tech_stack:
        project_context = f"Tech stack: {', '.join(project.tech_stack)}"

    system_instruction, user_prompt = build_prompt(
        user_message=message,
        retrieved_chunks=[] if blocked_broad_dump else retrieved_chunks,
        recent_history=[] if blocked_broad_dump else recent_history,
        project_name=project.name,
        project_context=project_context,
        structured_facts=[] if blocked_broad_dump else structured_facts,
        cross_project_sections=cross_project_sections,
        cross_project_note=cross_project_note,
    )

    return (
        query_embedding,
        retrieved_chunks,
        structured_facts,
        recalled_projects,
        blocked_broad_dump,
        system_instruction,
        user_prompt,
    )


async def _store_turn_episodes(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    user_message: str,
    response_text: str,
) -> tuple[uuid.UUID, uuid.UUID]:
    """Commit both conversation turns quickly in one short transactional DB session."""
    factory = get_session_factory()
    async with factory() as db:
        user_ep = await store_episode(
            db=db,
            project_id=project_id,
            session_id=session_id,
            role="user",
            content=user_message,
            token_count=len(user_message) // 4,
        )
        assistant_ep = await store_episode(
            db=db,
            project_id=project_id,
            session_id=session_id,
            role="assistant",
            content=response_text,
            token_count=len(response_text) // 4,
        )
        await db.commit()
        return user_ep.id, assistant_ep.id


async def _finalize_chat_turn_background(
    project_id: uuid.UUID,
    session_id: uuid.UUID,
    user_episode_id: uuid.UUID,
    assistant_episode_id: uuid.UUID,
    user_message: str,
    response_text: str,
    query_embedding: list[float] | None,
) -> None:
    """
    Post-response background work: embed assistant reply, extract structured facts,
    batch-upsert vectors to Qdrant, and persist embedding_ids + extracted facts.
    """
    try:
        from app.llm.fact_extractor import extract_facts

        response_embedding, extracted_facts = await asyncio.gather(
            generate_embedding(response_text),
            extract_facts(user_message, response_text),
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        qdrant_items = []
        user_point_id = None
        assistant_point_id = None

        if query_embedding:
            user_point_id = str(user_episode_id).replace("-", "")
            qdrant_items.append((
                user_point_id,
                query_embedding,
                {
                    "content": user_message,
                    "role": "user",
                    "source_type": "conversation",
                    "session_id": str(session_id),
                    "created_at": now_iso,
                },
            ))

        if response_embedding:
            assistant_point_id = str(assistant_episode_id).replace("-", "")
            qdrant_items.append((
                assistant_point_id,
                response_embedding,
                {
                    "content": response_text,
                    "role": "assistant",
                    "source_type": "conversation",
                    "session_id": str(session_id),
                    "created_at": now_iso,
                },
            ))

        if qdrant_items:
            await upsert_embeddings_batch(project_id, qdrant_items)

        if user_point_id or assistant_point_id or extracted_facts:
            factory = get_session_factory()
            async with factory() as db:
                # Skip writes if project was already deleted
                proj_res = await db.execute(
                    select(Project.id).where(
                        Project.id == project_id,
                        Project.status != "deleted",
                    )
                )
                if not proj_res.scalar_one_or_none():
                    return

                if user_point_id:
                    await db.execute(
                        update(MemoryEpisode)
                        .where(MemoryEpisode.id == user_episode_id)
                        .values(embedding_id=user_point_id)
                    )
                if assistant_point_id:
                    await db.execute(
                        update(MemoryEpisode)
                        .where(MemoryEpisode.id == assistant_episode_id)
                        .values(embedding_id=assistant_point_id)
                    )
                if extracted_facts:
                    await store_facts_batch(
                        db=db,
                        project_id=project_id,
                        facts_data=extracted_facts,
                        source="conversation",
                    )
                await db.commit()

        # Phase 3: Run non-blocking self-healing check (respects Upstash cooldown, never fails chat)
        try:
            await run_project_self_healing(project_id, force=False, use_llm_judge=bool(extracted_facts))
        except Exception as heal_err:
            logger.warning("chat_self_healing_skipped", project_id=str(project_id), error=str(heal_err)[:150])
    except Exception as e:
        logger.warning("chat_background_finalize_failed", project_id=str(project_id), error=str(e)[:200])


@router.post(
    "/{project_id}",
    response_model=ChatResponse,
    responses={404: {"model": ErrorResponse}},
)
async def chat(
    project_id: uuid.UUID,
    payload: ChatMessage,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_current_user_id),
):
    """
    Send a message to the project's AI assistant.
    Parallelizes retrieval, commits conversation turns cleanly, and runs
    vector upserts + fact extraction in the background after returning.
    """
    session_id = payload.session_id or uuid.uuid4()
    clean_message = payload.message.strip()
    serialized_attachments = [a.model_dump(mode="json") for a in payload.attachments]
    encoded_user_msg = encode_message_with_attachments(clean_message, serialized_attachments)

    # Handle sharing file(s) without accompanying prompt text cleanly and immediately
    if not clean_message and payload.attachments:
        from app.api.projects import _get_user_project

        await run_readonly(lambda db: _get_user_project(db, project_id, user_id))
        if len(payload.attachments) == 1:
            att = payload.attachments[0]
            response_text = (
                f"Shared **{att.filename}** (v{att.version}, {att.chunk_count} chunks indexed, "
                f"{att.facts_extracted} facts extracted) and saved it to your project Files. "
                "Ask anything about it whenever you're ready."
            )
        else:
            names = ", ".join(f"**{a.filename}**" for a in payload.attachments)
            response_text = (
                f"Shared {len(payload.attachments)} files ({names}) and saved them to your "
                "project Files. Ask anything about them whenever you're ready."
            )

        try:
            await _store_turn_episodes(
                project_id=project_id,
                session_id=session_id,
                user_message=encoded_user_msg,
                response_text=response_text,
            )
        except Exception as e:
            logger.error("chat_file_only_storage_error", error=str(e)[:200])

        return ChatResponse(
            response=response_text,
            session_id=session_id,
            sources_used=len(payload.attachments),
            attachments=payload.attachments,
        )

    rag_message = clean_message
    if payload.attachments:
        attached_names = ", ".join(a.filename for a in payload.attachments)
        rag_message = f"{clean_message}\n\n[Attached files: {attached_names}]"

    (
        query_embedding,
        retrieved_chunks,
        structured_facts,
        recalled_projects,
        blocked_broad_dump,
        system_instruction,
        user_prompt,
    ) = await _prepare_chat_inputs(
        project_id,
        user_id,
        session_id,
        rag_message,
        raw_user_text=clean_message,
    )

    if blocked_broad_dump:
        try:
            await _store_turn_episodes(
                project_id=project_id,
                session_id=session_id,
                user_message=encoded_user_msg,
                response_text=_BROAD_DUMP_REFUSAL,
            )
        except Exception as e:
            logger.error("chat_guardrail_storage_error", error=str(e)[:200])

        return ChatResponse(
            response=_BROAD_DUMP_REFUSAL,
            session_id=session_id,
            sources_used=0,
            attachments=payload.attachments,
            recalled_projects=[],
        )

    try:
        response_text = await generate_response(
            prompt=user_prompt,
            system_instruction=system_instruction,
        )
    except Exception as e:
        logger.error(
            "chat_llm_error",
            project_id=str(project_id),
            error=str(e)[:200],
        )
        is_quota = "quota" in str(e).lower()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS if is_quota else status.HTTP_502_BAD_GATEWAY,
            detail={
                "error": {
                    "code": "RATE_LIMITED" if is_quota else "LLM_ERROR",
                    "message": (
                        "AI rate limit temporarily reached. Please wait a moment and try again."
                        if is_quota
                        else "Failed to generate a response. Please try again."
                    ),
                    "details": {},
                }
            },
        )

    stored_assistant_text = encode_assistant_with_recalled(response_text, recalled_projects)

    try:
        user_ep_id, assistant_ep_id = await _store_turn_episodes(
            project_id=project_id,
            session_id=session_id,
            user_message=encoded_user_msg,
            response_text=stored_assistant_text,
        )
        # Skip copying foreign-project summaries into this workspace's semantic/fact stores
        if not recalled_projects:
            background_tasks.add_task(
                _finalize_chat_turn_background,
                project_id,
                session_id,
                user_ep_id,
                assistant_ep_id,
                plain_episode_text(encoded_user_msg),
                response_text,
                query_embedding,
            )
    except Exception as e:
        logger.error("chat_storage_error", error=str(e)[:200])

    logger.info(
        "chat_complete",
        project_id=str(project_id),
        session_id=str(session_id),
        sources_used=len(retrieved_chunks),
        facts_in_context=len(structured_facts),
        recalled_projects=len(recalled_projects),
    )

    gap_hint = (
        None
        if recalled_projects
        else build_chat_gap_hint(clean_message, retrieved_chunks, structured_facts)
    )

    return ChatResponse(
        response=response_text,
        session_id=session_id,
        sources_used=len(retrieved_chunks) + len(recalled_projects),
        attachments=payload.attachments,
        recalled_projects=[CrossProjectMatch(**m) for m in recalled_projects],
        knowledge_gap_hint=gap_hint,
    )


@router.post(
    "/{project_id}/stream",
    responses={404: {"model": ErrorResponse}},
)
async def chat_stream(
    project_id: uuid.UUID,
    payload: ChatMessage,
    user_id: str = Depends(get_current_user_id),
):
    """
    SSE streaming chat endpoint.
    Parallelizes retrieval, streams tokens immediately, commits turns after stream,
    and runs Qdrant embedding + fact extraction in the background.
    """
    session_id = payload.session_id or uuid.uuid4()
    clean_message = payload.message.strip()
    serialized_attachments = [a.model_dump(mode="json") for a in payload.attachments]
    encoded_user_msg = encode_message_with_attachments(clean_message, serialized_attachments)
    rag_message = clean_message or plain_episode_text(encoded_user_msg)
    if clean_message and payload.attachments:
        rag_message = f"{clean_message}\n\n[Attached files: {', '.join(a.filename for a in payload.attachments)}]"

    (
        query_embedding,
        retrieved_chunks,
        structured_facts,
        recalled_projects,
        blocked_broad_dump,
        system_instruction,
        user_prompt,
    ) = await _prepare_chat_inputs(
        project_id,
        user_id,
        session_id,
        rag_message,
        raw_user_text=clean_message,
    )

    gap_hint = (
        None
        if (blocked_broad_dump or recalled_projects)
        else build_chat_gap_hint(clean_message, retrieved_chunks, structured_facts)
    )

    async def event_generator():
        """Generate SSE events from Gemini streaming response."""
        full_response = []

        try:
            yield {
                "event": "metadata",
                "data": json.dumps({
                    "session_id": str(session_id),
                    "sources_used": 0 if blocked_broad_dump else len(retrieved_chunks) + len(recalled_projects),
                    "recalled_projects": [
                        {**m, "project_id": str(m["project_id"])} for m in recalled_projects
                    ],
                    "knowledge_gap_hint": gap_hint,
                }),
            }

            if blocked_broad_dump:
                full_response.append(_BROAD_DUMP_REFUSAL)
                yield {
                    "event": "chunk",
                    "data": json.dumps({"text": _BROAD_DUMP_REFUSAL}),
                }
            else:
                async for chunk in generate_response_stream(
                    prompt=user_prompt,
                    system_instruction=system_instruction,
                ):
                    full_response.append(chunk)
                    yield {
                        "event": "chunk",
                        "data": json.dumps({"text": chunk}),
                    }

            complete_response = "".join(full_response)
            stored_complete = encode_assistant_with_recalled(complete_response, recalled_projects)

            try:
                user_ep_id, assistant_ep_id = await _store_turn_episodes(
                    project_id=project_id,
                    session_id=session_id,
                    user_message=encoded_user_msg,
                    response_text=stored_complete,
                )
                if not blocked_broad_dump and not recalled_projects:
                    task = asyncio.create_task(
                        _finalize_chat_turn_background(
                            project_id,
                            session_id,
                            user_ep_id,
                            assistant_ep_id,
                            plain_episode_text(encoded_user_msg),
                            complete_response,
                            query_embedding,
                        )
                    )
                    _background_tasks_refs.add(task)
                    task.add_done_callback(_background_tasks_refs.discard)
            except Exception as store_err:
                logger.error("stream_store_error", error=str(store_err)[:200])

            yield {
                "event": "done",
                "data": json.dumps({
                    "session_id": str(session_id),
                    "total_length": len(complete_response),
                }),
            }

        except Exception as e:
            logger.error("stream_error", error=str(e)[:200])
            yield {
                "event": "error",
                "data": json.dumps({
                    "error": {
                        "code": "STREAM_ERROR",
                        "message": "An error occurred during streaming.",
                    }
                }),
            }

    return EventSourceResponse(event_generator())
