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


@router.get("/health/test-session")
async def health_test_session():
    """Debug: test DB via ORM session (same path as login) to diagnose 503s."""
    from app.db.session import get_session_factory
    from sqlalchemy import select, text
    from app.db.models import User

    results = {}

    # Test 1: Raw text query via session
    factory = get_session_factory()
    try:
        async with factory() as session:
            row = await session.execute(text("SELECT count(*) FROM users"))
            count = row.scalar()
            results["raw_query"] = f"ok ({count} users)"
    except Exception as e:
        results["raw_query"] = f"FAILED: {type(e).__name__}: {str(e)[:300]}"

    # Test 2: ORM query via session (same as login does)
    try:
        async with factory() as session:
            result = await session.execute(
                select(User).where(User.email == "pulkitchugh1611@gmail.com")
            )
            user = result.scalar_one_or_none()
            if user:
                results["orm_query"] = f"ok (found user {user.email}, active={user.is_active})"
                results["password_hash_prefix"] = user.hashed_password[:20] + "..." if user.hashed_password else "NONE"
            else:
                results["orm_query"] = "ok (user NOT FOUND)"
    except Exception as e:
        results["orm_query"] = f"FAILED: {type(e).__name__}: {str(e)[:300]}"

    # Test 3: ORM query for the working account
    try:
        async with factory() as session:
            result = await session.execute(
                select(User).where(User.email == "pulkitchugh1111@gmail.com")
            )
            user = result.scalar_one_or_none()
            if user:
                results["orm_query_1111"] = f"ok (found user {user.email}, active={user.is_active})"
                results["password_hash_prefix_1111"] = user.hashed_password[:20] + "..." if user.hashed_password else "NONE"
            else:
                results["orm_query_1111"] = "ok (user NOT FOUND)"
    except Exception as e:
        results["orm_query_1111"] = f"FAILED: {type(e).__name__}: {str(e)[:300]}"

    return results

