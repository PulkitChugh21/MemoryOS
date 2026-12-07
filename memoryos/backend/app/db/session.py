"""
MemoryOS Backend — Async Database Session Factory
Creates async SQLAlchemy sessions connected to Supabase PostgreSQL.
"""

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

# Engine is created lazily on first import
_engine = None
_session_factory = None


def is_external_pooler(database_url: str) -> bool:
    """Return True when connecting through Supabase Supavisor/PgBouncer pooler."""
    return "pooler.supabase.com" in database_url or ":6543" in database_url


def get_engine():
    """Get or create the async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        use_null_pool = is_external_pooler(settings.database_url)
        pool_kwargs = (
            {"poolclass": NullPool}
            if use_null_pool
            else {
                "pool_size": 5,
                "max_overflow": 10,
                "pool_pre_ping": True,
                "pool_recycle": 300,
            }
        )
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.app_debug,
            **pool_kwargs,
            # PgBouncer / Supavisor does not support asyncpg prepared statement caching.
            connect_args={
                "statement_cache_size": 0,
                "prepared_statement_cache_size": 0,
                "timeout": 15,
            },
        )
    return _engine


def get_session_factory():
    """Get or create the async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def get_db() -> AsyncSession:
    """
    FastAPI dependency: yields an async database session.
    Session is automatically closed after the request completes.
    Usage in routes:
        async def my_route(db: AsyncSession = Depends(get_db)):
    """
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            try:
                await session.rollback()
            except Exception:
                pass  # Connection may already be closed/dropped by PgBouncer
            raise
        finally:
            try:
                await session.close()
            except Exception:
                pass


async def dispose_engine():
    """Dispose the engine on app shutdown to clean up connections."""
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
