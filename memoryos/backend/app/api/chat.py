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
    encode_message_with_attachments,
    get_recent_episodes,
    plain_episode_text,
    store_episode,
)
from app.memory.retrieval import retrieve_context
from app.memory.semantic import scroll_file_chunks, upsert_embeddings_batch
from app.memory.structured import get_all_facts_text, store_facts_batch
from app.schemas import ChatMessage, ChatResponse, ErrorResponse

logger = get_logger("api.chat")
router = APIRouter(prefix="/chat", tags=["Chat"])

_background_tasks_refs: set[asyncio.Task] = set()


async def _prepare_chat_inputs(
    project_id: uuid.UUID,
    user_id: str,
    session_id: uuid.UUID,
    message: str,
):
    """
    Run project verification, episode/fact loads, query embedding, and Qdrant
    file-chunk scroll concurrently in a single parallel phase.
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

    project_context = ""
    if project.tech_stack:
        project_context = f"Tech stack: {', '.join(project.tech_stack)}"

    system_instruction, user_prompt = build_prompt(
        user_message=message,
        retrieved_chunks=retrieved_chunks,
        recent_history=recent_history,
        project_name=project.name,
        project_context=project_context,
        structured_facts=structured_facts,
    )

    return query_embedding, retrieved_chunks, structured_facts, system_instruction, user_prompt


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

    query_embedding, retrieved_chunks, structured_facts, system_instruction, user_prompt = (
        await _prepare_chat_inputs(project_id, user_id, session_id, rag_message)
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

    try:
        user_ep_id, assistant_ep_id = await _store_turn_episodes(
            project_id=project_id,
            session_id=session_id,
            user_message=encoded_user_msg,
            response_text=response_text,
        )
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
    )

    return ChatResponse(
        response=response_text,
        session_id=session_id,
        sources_used=len(retrieved_chunks),
        attachments=payload.attachments,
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

    query_embedding, retrieved_chunks, _, system_instruction, user_prompt = (
        await _prepare_chat_inputs(project_id, user_id, session_id, rag_message)
    )

    async def event_generator():
        """Generate SSE events from Gemini streaming response."""
        full_response = []

        try:
            yield {
                "event": "metadata",
                "data": json.dumps({
                    "session_id": str(session_id),
                    "sources_used": len(retrieved_chunks),
                }),
            }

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

            try:
                user_ep_id, assistant_ep_id = await _store_turn_episodes(
                    project_id=project_id,
                    session_id=session_id,
                    user_message=encoded_user_msg,
                    response_text=complete_response,
                )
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
