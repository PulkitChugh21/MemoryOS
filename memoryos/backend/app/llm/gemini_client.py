"""
MemoryOS Backend — Gemini API Client
Wrapper for Gemini LLM with fast-fail quota handling and automatic model fallback.
Currently uses gemini-3.5-flash-lite (primary) with gemini-flash-lite-latest fallback.
"""

import asyncio
from typing import AsyncGenerator, Optional

import google.generativeai as genai
from google.api_core import exceptions as google_exceptions
from google.api_core.retry import Retry

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("llm.gemini")

_configured = False

# Disable long gRPC 429 retry loops so quota errors fail fast and fall back cleanly
_NO_LONG_RETRY = Retry(maximum=0.0, deadline=30.0)


def _ensure_configured():
    """Configure the Gemini API key once."""
    global _configured
    if not _configured:
        settings = get_settings()
        genai.configure(api_key=settings.gemini_api_key)
        _configured = True
        logger.info("gemini_api_configured")


def _candidate_models(preferred_model: Optional[str] = None) -> list[str]:
    """Build ordered, deduplicated list of candidate Gemini models."""
    settings = get_settings()
    ordered = []
    for name in [preferred_model or settings.llm_model, *settings.llm_fallback_models]:
        if name and name not in ordered:
            ordered.append(name)
    return ordered


def _is_retryable_or_quota(exc: Exception) -> bool:
    """Return True if an error warrants trying another model or transient retry."""
    if isinstance(exc, google_exceptions.ResourceExhausted):
        return True
    err = str(exc).lower()
    return any(k in err for k in ["429", "quota", "not found", "404", "503", "overloaded", "deadline", "timeout"])


async def generate_response(
    prompt: str,
    system_instruction: Optional[str] = None,
    max_retries: int = 2,
    model_name: Optional[str] = None,
    max_output_tokens: Optional[int] = None,
    temperature: Optional[float] = None,
) -> str:
    """
    Generate a complete response from Gemini.
    Tries primary model, falling back across configured Flash models on quota/transient errors.
    """
    _ensure_configured()
    settings = get_settings()
    candidates = _candidate_models(model_name)
    last_error: Optional[Exception] = None

    for idx, candidate in enumerate(candidates):
        model = genai.GenerativeModel(
            model_name=candidate,
            system_instruction=system_instruction,
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=max_output_tokens or settings.llm_max_output_tokens,
                temperature=settings.llm_temperature if temperature is None else temperature,
            ),
        )

        for attempt in range(max_retries):
            try:
                response = await asyncio.to_thread(
                    model.generate_content,
                    prompt,
                    request_options={"timeout": 30, "retry": _NO_LONG_RETRY},
                )
                if idx > 0:
                    logger.info("gemini_fallback_succeeded", model=candidate)
                return response.text

            except google_exceptions.ResourceExhausted as e:
                logger.warning("gemini_model_quota_exhausted", model=candidate, error=str(e)[:120])
                last_error = e
                break  # Try next fallback model immediately

            except Exception as e:
                last_error = e
                err_lower = str(e).lower()
                is_transient = any(k in err_lower for k in ["rate limit", "timeout", "503", "overloaded", "deadline"])
                if is_transient and attempt < max_retries - 1:
                    wait_time = 2 ** attempt
                    logger.warning("gemini_retry", model=candidate, attempt=attempt + 1, wait_seconds=wait_time)
                    await asyncio.sleep(wait_time)
                else:
                    logger.warning("gemini_model_failed", model=candidate, error=str(e)[:150])
                    if _is_retryable_or_quota(e):
                        break  # Try next fallback model
                    raise

    if isinstance(last_error, google_exceptions.ResourceExhausted):
        raise RuntimeError(
            "Gemini API quota exhausted across configured models. Please wait a minute and try again."
        ) from last_error
    if last_error:
        raise last_error
    raise RuntimeError("No Gemini models available.")


async def generate_fast_response(
    prompt: str,
    max_output_tokens: int = 1024,
    temperature: float = 0.1,
) -> str:
    """Fast-tier Gemini helper for background extraction and diff summaries."""
    settings = get_settings()
    return await generate_response(
        prompt=prompt,
        max_retries=1,
        model_name=settings.llm_fast_model,
        max_output_tokens=max_output_tokens,
        temperature=temperature,
    )


async def generate_response_stream(
    prompt: str,
    system_instruction: Optional[str] = None,
    max_retries: int = 2,
) -> AsyncGenerator[str, None]:
    """
    Stream a response from Gemini chunk by chunk with fallback on quota errors.
    Used for SSE streaming in the chat endpoint.
    """
    _ensure_configured()
    settings = get_settings()
    candidates = _candidate_models()
    last_error: Optional[Exception] = None

    for candidate in candidates:
        model = genai.GenerativeModel(
            model_name=candidate,
            system_instruction=system_instruction,
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=settings.llm_max_output_tokens,
                temperature=settings.llm_temperature,
            ),
        )

        for attempt in range(max_retries):
            try:
                response = await asyncio.to_thread(
                    model.generate_content,
                    prompt,
                    stream=True,
                    request_options={"timeout": 30, "retry": _NO_LONG_RETRY},
                )
                for chunk in response:
                    if chunk.text:
                        yield chunk.text
                return

            except google_exceptions.ResourceExhausted as e:
                logger.warning("gemini_stream_quota_exhausted", model=candidate, error=str(e)[:120])
                last_error = e
                break

            except Exception as e:
                last_error = e
                err_lower = str(e).lower()
                is_transient = any(k in err_lower for k in ["rate limit", "timeout", "503", "overloaded", "deadline"])
                if is_transient and attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
                else:
                    logger.warning("gemini_stream_model_failed", model=candidate, error=str(e)[:150])
                    if _is_retryable_or_quota(e):
                        break
                    raise

    if isinstance(last_error, google_exceptions.ResourceExhausted):
        raise RuntimeError("Gemini API quota exhausted. Please try again in a minute.") from last_error
    if last_error:
        raise last_error
