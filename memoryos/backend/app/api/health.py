"""
MemoryOS Backend — Health Check Route
"""

import os
from fastapi import APIRouter
from app.core.config import get_settings
from app.core.logging import get_logger
from app.schemas import HealthResponse

router = APIRouter(tags=["Health"])
logger = get_logger("api.health")


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint for Railway monitoring."""
    settings = get_settings()
    services = {}

    # Check database
    try:
        from app.db.session import get_engine
        engine = get_engine()
        services["database"] = "configured"
    except Exception:
        services["database"] = "error"

    # Check Qdrant
    try:
        from app.memory.semantic import get_qdrant_client
        client = get_qdrant_client()
        services["qdrant"] = "connected"
    except Exception:
        services["qdrant"] = "error"

    # Check Gemini
    services["gemini"] = "configured" if settings.gemini_api_key else "missing"

    # Check Phase 3 Redis / Feedback Email services
    services["redis"] = (
        "configured"
        if (settings.upstash_redis_rest_url and settings.upstash_redis_rest_token)
        else "fallback_memory"
    )
    services["feedback_email"] = "configured" if settings.resend_api_key else "unconfigured"

    return HealthResponse(
        status="ok",
        version="0.3.0",
        phase=3,
        services=services,
    )


@router.get("/health/debug")
async def health_debug():
    """Debug endpoint — tests actual database connection and reports CORS config."""
    settings = get_settings()
    results = {}

    # Test actual DB connection
    try:
        from app.db.session import get_engine
        from sqlalchemy import text
        engine = get_engine()
        async with engine.connect() as conn:
            row = await conn.execute(text("SELECT 1"))
            results["database"] = "connected_ok"
    except Exception as e:
        results["database"] = f"FAILED: {type(e).__name__}: {str(e)}"

    # Test Qdrant
    try:
        from app.memory.semantic import get_qdrant_client
        import asyncio
        client = get_qdrant_client()
        collections = await asyncio.to_thread(client.get_collections)
        results["qdrant"] = f"connected_ok ({len(collections.collections)} collections)"
    except Exception as e:
        results["qdrant"] = f"FAILED: {type(e).__name__}: {str(e)}"

    # CORS config
    results["cors_origins"] = settings.cors_origins_list
    results["cors_env_raw"] = os.environ.get("CORS_ORIGINS", "NOT_SET")

    # DB URL (masked) + pool mode
    from app.db.session import is_external_pooler
    db_url = settings.database_url
    if "@" in db_url:
        host_part = db_url.split("@")[1]
        masked = db_url.split("@")[0][:20] + "...@" + host_part[:30] + "..."
        port_part = host_part.split("/")[0].split(":")[-1] if ":" in host_part.split("/")[0] else "default"
    else:
        masked = "invalid_format"
        port_part = "unknown"
    results["database_url_masked"] = masked
    results["database_port"] = port_part
    results["database_pool_mode"] = "queue_pool_resilient" if is_external_pooler(db_url) else "queue_pool"

    return results

