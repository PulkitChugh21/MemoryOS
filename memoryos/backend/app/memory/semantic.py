"""
MemoryOS Backend — Semantic Memory (Tier 2)
Qdrant vector store read/write for embedding-based retrieval.
Collection per project: project_{project_id}_memories (Architecture.md §5).
"""

import asyncio
import uuid
from typing import Optional

from qdrant_client import QdrantClient
from qdrant_client.http import models as qdrant_models
from qdrant_client.http.exceptions import UnexpectedResponse

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("memory.semantic")

# Module-level client singleton and confirmed collection cache
_client: Optional[QdrantClient] = None
_known_collections: set[str] = set()


def get_qdrant_client() -> QdrantClient:
    """Get or create the Qdrant client singleton."""
    global _client
    if _client is None:
        settings = get_settings()
        _client = QdrantClient(
            url=settings.qdrant_url,
            api_key=settings.qdrant_api_key,
            timeout=30,
        )
        logger.info("qdrant_client_connected", url=settings.qdrant_url)
    return _client


def _collection_name(project_id: uuid.UUID) -> str:
    """
    Generate collection name for a project.
    Format: project_{project_id}_memories (Architecture.md §5)
    """
    return f"project_{str(project_id).replace('-', '_')}_memories"


async def ensure_collection(project_id: uuid.UUID, force_refresh: bool = False) -> str:
    """
    Create the Qdrant collection for a project if it doesn't exist.
    Uses gemini-embedding-001 (3072-dim), cosine distance.
    Auto-recreates if existing collection has a dimension mismatch.
    Caches verified collection names in-process to avoid per-upsert get_collection RTTs.
    """
    collection = _collection_name(project_id)
    if not force_refresh and collection in _known_collections:
        return collection

    client = get_qdrant_client()
    settings = get_settings()
    need_create = False

    try:
        info = await asyncio.to_thread(client.get_collection, collection)
        # Check if vector dimension matches current embedding model
        existing_dim = info.config.params.vectors.size
        if existing_dim != settings.embedding_dimension:
            logger.warning(
                "collection_dimension_mismatch",
                collection=collection,
                existing=existing_dim,
                expected=settings.embedding_dimension,
            )
            _known_collections.discard(collection)
            await asyncio.to_thread(client.delete_collection, collection)
            need_create = True
        else:
            _known_collections.add(collection)
            logger.debug("collection_exists", collection=collection)
    except (UnexpectedResponse, Exception):
        need_create = True

    if need_create:
        await asyncio.to_thread(
            client.create_collection,
            collection_name=collection,
            vectors_config=qdrant_models.VectorParams(
                size=settings.embedding_dimension,
                distance=qdrant_models.Distance.COSINE,
            ),
        )

        # Create payload indexes in parallel for efficient filtering
        await asyncio.gather(
            asyncio.to_thread(
                client.create_payload_index,
                collection_name=collection,
                field_name="source_type",
                field_schema=qdrant_models.PayloadSchemaType.KEYWORD,
            ),
            asyncio.to_thread(
                client.create_payload_index,
                collection_name=collection,
                field_name="created_at",
                field_schema=qdrant_models.PayloadSchemaType.FLOAT,
            ),
        )
        _known_collections.add(collection)

        logger.info(
            "collection_created",
            collection=collection,
            dimension=settings.embedding_dimension,
        )

    return collection


async def upsert_embeddings_batch(
    project_id: uuid.UUID,
    items: list[tuple[str, list[float], dict]],
) -> int:
    """
    Batch-upsert multiple vectors into Qdrant in a single HTTP request.
    items: list of (point_id, vector, payload) tuples.
    """
    if not items:
        return 0

    client = get_qdrant_client()
    collection = await ensure_collection(project_id)
    points = [
        qdrant_models.PointStruct(id=pid, vector=vec, payload=payload)
        for pid, vec, payload in items
    ]

    try:
        await asyncio.to_thread(client.upsert, collection_name=collection, points=points)
    except Exception:
        # Collection may have been deleted externally — re-verify once and retry
        _known_collections.discard(collection)
        collection = await ensure_collection(project_id, force_refresh=True)
        await asyncio.to_thread(client.upsert, collection_name=collection, points=points)

    logger.debug(
        "embeddings_batch_upserted",
        collection=collection,
        count=len(points),
    )
    return len(points)


async def upsert_embedding(
    project_id: uuid.UUID,
    point_id: str,
    vector: list[float],
    payload: dict,
) -> None:
    """
    Upsert a single vector with metadata into the project's collection.
    """
    await upsert_embeddings_batch(project_id, [(point_id, vector, payload)])


async def search_similar(
    project_id: uuid.UUID,
    query_vector: list[float],
    top_k: int = 8,
    score_threshold: float = 0.3,
) -> list[dict]:
    """
    Search for similar memories in the project's vector collection.

    Returns a list of dicts with: id, score, content, source_type, created_at.
    Results are already ranked by cosine similarity.
    """
    client = get_qdrant_client()
    collection = _collection_name(project_id)

    try:
        results = await asyncio.to_thread(
            client.search,
            collection_name=collection,
            query_vector=query_vector,
            limit=top_k,
            score_threshold=score_threshold,
        )
    except (UnexpectedResponse, Exception) as e:
        logger.warning(
            "search_failed",
            collection=collection,
            error=str(e),
        )
        return []

    return [
        {
            "id": str(hit.id),
            "score": hit.score,
            "content": hit.payload.get("content", ""),
            "source_type": hit.payload.get("source_type", "unknown"),
            "filename": hit.payload.get("filename", ""),
            "role": hit.payload.get("role", ""),
            "created_at": hit.payload.get("created_at", ""),
        }
        for hit in results
    ]


async def scroll_file_chunks(
    project_id: uuid.UUID,
    limit: int = 200,
) -> list[dict]:
    """
    Fetch embedded file chunks from the project's Qdrant collection for BM25 indexing.
    Returns empty list gracefully if the collection does not exist yet.
    """
    client = get_qdrant_client()
    collection = _collection_name(project_id)

    try:
        points, _ = await asyncio.to_thread(
            client.scroll,
            collection_name=collection,
            scroll_filter=qdrant_models.Filter(
                must=[
                    qdrant_models.FieldCondition(
                        key="source_type",
                        match=qdrant_models.MatchValue(value="file"),
                    )
                ]
            ),
            limit=limit,
            with_payload=True,
            with_vectors=False,
        )
    except (UnexpectedResponse, Exception) as e:
        logger.debug("scroll_file_chunks_skipped", collection=collection, error=str(e)[:120])
        return []

    return [
        {
            "id": str(pt.id),
            "content": pt.payload.get("content", ""),
            "source_type": "file",
            "filename": pt.payload.get("filename", ""),
            "created_at": pt.payload.get("created_at", ""),
        }
        for pt in points
        if pt.payload and pt.payload.get("content")
    ]


async def delete_collection(project_id: uuid.UUID) -> None:
    """Delete the entire Qdrant collection for a project (used on project deletion)."""
    client = get_qdrant_client()
    collection = _collection_name(project_id)
    _known_collections.discard(collection)

    try:
        await asyncio.to_thread(client.delete_collection, collection)
        logger.info("collection_deleted", collection=collection)
    except Exception as e:
        logger.warning("collection_delete_failed", collection=collection, error=str(e))


async def get_collection_info(project_id: uuid.UUID) -> Optional[dict]:
    """Get collection stats (vector count, etc.) for health monitoring."""
    client = get_qdrant_client()
    collection = _collection_name(project_id)

    try:
        info = await asyncio.to_thread(client.get_collection, collection)
        return {
            "name": collection,
            "vectors_count": info.vectors_count,
            "points_count": info.points_count,
            "status": info.status.value if info.status else "unknown",
        }
    except Exception:
        return None
