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

    return HealthResponse(
        status="ok",
        version="0.1.0",
        phase=1,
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
        client = get_qdrant_client()
        collections = client.get_collections()
        # Handle both sync and async return types
        if hasattr(collections, '__await__'):
            collections = await collections
        results["qdrant"] = f"connected_ok ({len(collections.collections)} collections)"
    except Exception as e:
        results["qdrant"] = f"FAILED: {type(e).__name__}: {str(e)}"

    # CORS config
    results["cors_origins"] = settings.cors_origins_list
    results["cors_env_raw"] = os.environ.get("CORS_ORIGINS", "NOT_SET")

    # DB URL (masked)
    db_url = settings.database_url
    if "@" in db_url:
        masked = db_url.split("@")[0][:20] + "...@" + db_url.split("@")[1][:30] + "..."
    else:
        masked = "invalid_format"
    results["database_url_masked"] = masked

    return results


@router.get("/health/users")
async def health_users():
    """Debug: list registered user emails and status (no passwords/tokens)."""
    try:
        from app.db.session import get_engine
        from sqlalchemy import text
        engine = get_engine()
        async with engine.connect() as conn:
            rows = await conn.execute(
                text("SELECT email, is_active, created_at FROM users ORDER BY created_at DESC LIMIT 20")
            )
            users = [{"email": r[0], "is_active": r[1], "created_at": str(r[2])} for r in rows]
            return {"users": users, "count": len(users)}
    except Exception as e:
        return {"error": f"{type(e).__name__}: {str(e)[:300]}"}


@router.get("/health/migrate-phase2")
async def migrate_phase2():
    """
    Create Phase 2 tables (memory_facts, project_files) if they don't exist.
    Safe to call multiple times — uses CREATE TABLE IF NOT EXISTS.
    Remove this endpoint after migration is confirmed.
    """
    from app.db.session import get_engine
    from sqlalchemy import text

    engine = get_engine()
    results = {}

    create_memory_facts = """
    CREATE TABLE IF NOT EXISTS memory_facts (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        fact_type VARCHAR(50) NOT NULL,
        key VARCHAR(500) NOT NULL,
        value TEXT NOT NULL,
        source VARCHAR(50) NOT NULL DEFAULT 'conversation',
        source_episode_id UUID REFERENCES memory_episodes(id) ON DELETE SET NULL,
        confidence FLOAT DEFAULT 0.8,
        is_stale BOOLEAN DEFAULT FALSE,
        ttl_days INTEGER,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS ix_facts_project_type ON memory_facts(project_id, fact_type);
    CREATE INDEX IF NOT EXISTS ix_facts_project_key ON memory_facts(project_id, key);
    CREATE INDEX IF NOT EXISTS ix_facts_project_stale ON memory_facts(project_id, is_stale);
    """

    create_project_files = """
    CREATE TABLE IF NOT EXISTS project_files (
        id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
        project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        filename VARCHAR(500) NOT NULL,
        file_path VARCHAR(1000) NOT NULL,
        mime_type VARCHAR(100) NOT NULL DEFAULT 'text/plain',
        size_bytes INTEGER NOT NULL DEFAULT 0,
        version INTEGER NOT NULL DEFAULT 1,
        parent_version_id UUID REFERENCES project_files(id) ON DELETE SET NULL,
        diff_summary TEXT,
        chunk_count INTEGER NOT NULL DEFAULT 0,
        is_current BOOLEAN NOT NULL DEFAULT TRUE,
        uploaded_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    CREATE INDEX IF NOT EXISTS ix_files_project_filename ON project_files(project_id, filename, is_current);
    CREATE INDEX IF NOT EXISTS ix_files_project_current ON project_files(project_id, is_current);
    """

    async with engine.begin() as conn:
        try:
            await conn.execute(text(create_memory_facts))
            results["memory_facts"] = "created_or_exists"
        except Exception as e:
            results["memory_facts"] = f"FAILED: {type(e).__name__}: {str(e)[:200]}"

        try:
            await conn.execute(text(create_project_files))
            results["project_files"] = "created_or_exists"
        except Exception as e:
            results["project_files"] = f"FAILED: {type(e).__name__}: {str(e)[:200]}"

    # Verify
    async with engine.connect() as conn:
        for table in ["memory_facts", "project_files"]:
            try:
                row = await conn.execute(text(f"SELECT count(*) FROM {table}"))
                count = row.scalar()
                results[f"{table}_count"] = count
            except Exception as e:
                results[f"{table}_verify"] = f"FAILED: {str(e)[:100]}"

    return results

