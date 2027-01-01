"""
MemoryOS Backend — Rate Limiter & Duplicate Guard (Phase 3)
Uses Upstash Redis REST when configured, with thread-safe in-memory fallback
so public endpoints stay protected in every environment.
"""

import hashlib
import threading
import time
from collections import defaultdict, deque

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("services.rate_limit")

_lock = threading.Lock()
_ip_windows: dict[str, deque[float]] = defaultdict(deque)
_dup_cache: dict[str, float] = {}


def _get_redis_client():
    settings = get_settings()
    if not settings.upstash_redis_rest_url or not settings.upstash_redis_rest_token:
        return None
    try:
        from upstash_redis import Redis

        return Redis(
            url=settings.upstash_redis_rest_url,
            token=settings.upstash_redis_rest_token,
        )
    except Exception:
        return None


def check_feedback_rate_limit(client_ip: str) -> tuple[bool, int]:
    """
    Check per-IP submission rate limit.
    Returns (allowed: bool, remaining: int).
    """
    settings = get_settings()
    max_requests = max(1, settings.feedback_rate_limit_max)
    window = max(60, settings.feedback_rate_limit_window_seconds)
    ip_key = (client_ip or "unknown").strip()[:128]

    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            key = f"feedback_rl:{ip_key}"
            count = int(redis_client.incr(key))
            if count == 1:
                redis_client.expire(key, window)
            if count > max_requests:
                return False, 0
            return True, max(0, max_requests - count)
        except Exception as e:
            logger.warning("rate_limit_redis_fallback", error=str(e)[:120])

    # In-memory sliding window fallback
    now = time.monotonic()
    with _lock:
        dq = _ip_windows[ip_key]
        while dq and now - dq[0] >= window:
            dq.popleft()
        if len(dq) >= max_requests:
            return False, 0
        dq.append(now)
        return True, max(0, max_requests - len(dq))


def is_duplicate_feedback_submission(
    email: str,
    subject: str,
    description: str,
    ttl_seconds: int = 60,
) -> bool:
    """Detect accidental rapid double-submits of identical feedback within 60s."""
    raw = f"{email.strip().lower()}|{subject.strip()}|{description.strip()}"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]

    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            key = f"feedback_dup:{digest}"
            acquired = redis_client.set(key, "1", ex=ttl_seconds, nx=True)
            return not bool(acquired)
        except Exception as e:
            logger.warning("dup_guard_redis_fallback", error=str(e)[:120])

    now = time.monotonic()
    with _lock:
        expired = [k for k, ts in _dup_cache.items() if now - ts >= ttl_seconds]
        for k in expired:
            _dup_cache.pop(k, None)
        if digest in _dup_cache:
            return True
        _dup_cache[digest] = now
        return False


def reset_in_memory_rate_limits() -> None:
    """Clear in-memory rate-limit & dedup state (used in automated tests)."""
    with _lock:
        _ip_windows.clear()
        _dup_cache.clear()
