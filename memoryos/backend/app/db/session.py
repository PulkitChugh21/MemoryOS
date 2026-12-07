"""
MemoryOS Backend — Async Database Session Factory
Creates async SQLAlchemy sessions connected to Supabase PostgreSQL.
Uses bounded QueuePool with Supavisor-safe settings (zero statement cache,
45s recycle, and an AUTOCOMMIT read-only pool with automatic stale-socket retry).
"""

from collections.abc import Awaitable, Callable
from typing import TypeVar

from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

T = TypeVar("T")

# Engines are created lazily on first import
_engine = None
_session_factory = None
_readonly_engine = None
_readonly_session_factory = None


def is_external_pooler(database_url: str) -> bool:
    """Return True when connecting through Supabase Supavisor/PgBouncer pooler."""
    return "pooler.supabase.com" in database_url or ":6543" in database_url


def _common_connect_args() -> dict:
    """PgBouncer / Supavisor transaction mode does not support prepared statement caching."""
    return {
        "statement_cache_size": 0,
        "prepared_statement_cache_size": 0,
        "timeout": 15,
    }


def get_engine():
    """Get or create the async SQLAlchemy transactional engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.database_url,
            echo=settings.app_debug,
            pool_size=5,
            max_overflow=5,
            pool_pre_ping=True,
            pool_recycle=45,
            connect_args=_common_connect_args(),
        )
    return _engine


def get_readonly_engine():
    """
    Get or create the read-only pooled engine.
    Keeps explicit transaction mode (no AUTOCOMMIT) so Supavisor port 6543
    pins a Postgres backend across asyncpg prepare+execute, while avoiding
    pre_ping overhead via run_readonly() retry recovery.
    """
    global _readonly_engine
    if _readonly_engine is None:
        settings = get_settings()
        _readonly_engine = create_async_engine(
            settings.database_url,
            echo=settings.app_debug,
            pool_size=5,
            max_overflow=5,
            pool_pre_ping=False,
            pool_recycle=45,
            connect_args=_common_connect_args(),
        )
    return _readonly_engine


def get_session_factory():
    """Get or create the transactional async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


def get_readonly_session_factory():
    """Get or create the AUTOCOMMIT read-only session factory."""
    global _readonly_session_factory
    if _readonly_session_factory is None:
        _readonly_session_factory = async_sessionmaker(
            bind=get_readonly_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _readonly_session_factory


def _is_transient_connection_error(exc: Exception) -> bool:
    """Return True if an exception indicates a dropped/stale pooled DB socket or pooler reset."""
    if isinstance(exc, DBAPIError) and getattr(exc, "connection_invalidated", False):
        return True
    if isinstance(exc, (OSError, TimeoutError, ConnectionError, InterfaceError, OperationalError)):
        return True
    msg = str(exc).lower()
    return any(
        needle in msg
        for needle in (
            "connection was closed",
            "connection does not exist",
            "connection is closed",
            "reset by peer",
            "broken pipe",
            "underlying connection is closed",
            "prepared statement",
            "does not exist",
        )
    )


async def run_readonly(op: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """
    Execute a read-only DB coroutine on the read pool (BEGIN + query + auto-rollback, no COMMIT).
    Automatically invalidates dead pooled connections and retries once on disconnect.
    """
    factory = get_readonly_session_factory()
    for attempt in range(2):
        async with factory() as session:
            try:
                return await op(session)
            except Exception as exc:
                if _is_transient_connection_error(exc):
                    try:
                        await session.invalidate()
                    except Exception:
                        pass
                    if attempt == 0:
                        continue
                raise
    raise RuntimeError("Unreachable retry state in run_readonly")


async def get_db() -> AsyncSession:
    """
    FastAPI dependency: yields a transactional async database session.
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
    """Dispose all engines on app shutdown to clean up connections."""
    global _engine, _readonly_engine, _session_factory, _readonly_session_factory
    for eng in (_engine, _readonly_engine):
        if eng is not None:
            await eng.dispose()
    _engine = None
    _readonly_engine = None
    _session_factory = None
    _readonly_session_factory = None
