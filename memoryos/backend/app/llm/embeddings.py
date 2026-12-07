"""
MemoryOS Backend — Embedding Generation
Uses Gemini gemini-embedding-001 (3072-dim, free tier).
"""

import asyncio
from typing import Optional

import google.generativeai as genai
from google.api_core import exceptions as google_exceptions

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("llm.embeddings")

_configured = False


def _ensure_configured():
    """Configure the Gemini API key once."""
    global _configured
    if not _configured:
        settings = get_settings()
        genai.configure(api_key=settings.gemini_api_key)
        _configured = True


async def generate_embedding(
    text: str,
    task_type: str = "RETRIEVAL_DOCUMENT",
    max_retries: int = 3,
) -> Optional[list[float]]:
    """
    Generate a 3072-dim embedding vector using Gemini gemini-embedding-001.

    Args:
        text: The text to embed.
        task_type: One of RETRIEVAL_QUERY, RETRIEVAL_DOCUMENT, SEMANTIC_SIMILARITY,
                   CLASSIFICATION, CLUSTERING.
        max_retries: Max retry attempts (Rules.md §3).

    Returns:
        3072-dimensional float vector, or None on failure.
    """
    _ensure_configured()
    settings = get_settings()

    # Truncate very long texts to avoid API limits
    if len(text) > 10000:
        text = text[:10000]

    for attempt in range(max_retries):
        try:
            result = await asyncio.to_thread(
                genai.embed_content,
                model=settings.embedding_model,
                content=text,
                task_type=task_type,
            )
            embedding = result["embedding"]
            logger.debug(
                "embedding_generated",
                text_length=len(text),
                vector_dim=len(embedding),
            )
            return embedding

        except google_exceptions.ResourceExhausted as e:
            # Quota exhausted — fail fast, don't retry endlessly
            logger.error("embedding_quota_exhausted", error=str(e)[:150])
            return None

        except Exception as e:
            error_str = str(e).lower()
            is_transient = any(
                keyword in error_str
                for keyword in ["rate limit", "timeout", "503", "429"]
            )

            if is_transient and attempt < max_retries - 1:
                wait_time = 2 ** attempt
                logger.warning(
                    "embedding_retry",
                    attempt=attempt + 1,
                    wait_seconds=wait_time,
                    error=str(e)[:150],
                )
                await asyncio.sleep(wait_time)
            else:
                logger.error(
                    "embedding_failed",
                    text_length=len(text),
                    error=str(e)[:150],
                )
                return None


async def generate_embeddings_batch(
    texts: list[str],
    task_type: str = "RETRIEVAL_DOCUMENT",
    batch_size: int = 50,
    max_retries: int = 2,
) -> list[Optional[list[float]]]:
    """
    Generate 3072-dim embeddings for multiple texts using Gemini batch embed_content.
    Reduces N sequential HTTP calls down to ceil(N / batch_size) calls.
    Falls back cleanly to per-item concurrency if a batch call fails.
    """
    if not texts:
        return []
    if len(texts) == 1:
        return [await generate_embedding(texts[0], task_type=task_type, max_retries=max_retries)]

    _ensure_configured()
    settings = get_settings()
    truncated = [t[:10000] if len(t) > 10000 else t for t in texts]
    all_embeddings: list[Optional[list[float]]] = [None] * len(truncated)

    async def _embed_chunk_batch(start_idx: int, batch: list[str]) -> None:
        if len(batch) == 1:
            all_embeddings[start_idx] = await generate_embedding(
                batch[0], task_type=task_type, max_retries=max_retries
            )
            return

        for attempt in range(max_retries):
            try:
                result = await asyncio.to_thread(
                    genai.embed_content,
                    model=settings.embedding_model,
                    content=batch,
                    task_type=task_type,
                )
                vectors = result.get("embedding", [])
                if vectors and isinstance(vectors[0], (int, float)):
                    vectors = [vectors]
                if len(vectors) == len(batch):
                    for offset, vec in enumerate(vectors):
                        all_embeddings[start_idx + offset] = vec
                    return
            except google_exceptions.ResourceExhausted as e:
                logger.error("batch_embedding_quota_exhausted", error=str(e)[:150])
                return
            except Exception as e:
                err_lower = str(e).lower()
                is_transient = any(kw in err_lower for kw in ("rate limit", "timeout", "503", "429"))
                if is_transient and attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                    continue
                logger.warning("batch_embedding_fallback", batch_len=len(batch), error=str(e)[:150])
                break

        # Fallback: concurrent per-item embedding for this slice
        sem = asyncio.Semaphore(5)

        async def _single(item_offset: int, text: str) -> None:
            async with sem:
                all_embeddings[start_idx + item_offset] = await generate_embedding(
                    text, task_type=task_type, max_retries=max_retries
                )

        await asyncio.gather(*(_single(i, t) for i, t in enumerate(batch)))

    batches = [
        (i, truncated[i : i + batch_size])
        for i in range(0, len(truncated), batch_size)
    ]
    await asyncio.gather(*(_embed_chunk_batch(idx, b) for idx, b in batches))
    return all_embeddings


async def generate_query_embedding(query: str) -> Optional[list[float]]:
    """
    Generate an embedding optimized for query/retrieval.
    Uses RETRIEVAL_QUERY task type for better search results.
    """
    return await generate_embedding(text=query, task_type="RETRIEVAL_QUERY")
