"""
MemoryOS Backend — Configuration
Loads all environment variables via Pydantic Settings.
See .env.example for the full list and where to get each value.
"""

from pydantic_settings import BaseSettings
from pydantic import Field
from functools import lru_cache


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # --- App ---
    app_env: str = Field(default="development", alias="APP_ENV")
    app_debug: bool = Field(default=False, alias="APP_DEBUG")

    # --- Database (Supabase PostgreSQL) ---
    database_url: str = Field(..., alias="DATABASE_URL")

    # --- Supabase ---
    supabase_url: str = Field(..., alias="SUPABASE_URL")
    supabase_service_key: str = Field(..., alias="SUPABASE_SERVICE_KEY")
    supabase_anon_key: str = Field(default="", alias="SUPABASE_ANON_KEY")

    # --- Qdrant Cloud ---
    qdrant_url: str = Field(..., alias="QDRANT_URL")
    qdrant_api_key: str = Field(..., alias="QDRANT_API_KEY")

    # --- Upstash Redis ---
    upstash_redis_rest_url: str = Field(default="", alias="UPSTASH_REDIS_REST_URL")
    upstash_redis_rest_token: str = Field(default="", alias="UPSTASH_REDIS_REST_TOKEN")

    # --- Phase 3: Celery & Self-Healing ---
    celery_broker_url: str = Field(default="", alias="CELERY_BROKER_URL")
    self_healing_auto_scan_cooldown_seconds: int = Field(
        default=120, alias="SELF_HEALING_COOLDOWN_SECONDS"
    )
    episode_consolidation_days: int = Field(
        default=30, alias="EPISODE_CONSOLIDATION_DAYS"
    )

    # --- Phase 3: Feedback & Email Notifications (Resend REST API) ---
    resend_api_key: str = Field(default="", alias="RESEND_API_KEY")
    feedback_from_email: str = Field(
        default="MemoryOS Feedback <onboarding@resend.dev>",
        alias="FEEDBACK_FROM_EMAIL",
    )
    feedback_to_email: str = Field(
        default="support.memoryos@gmail.com", alias="FEEDBACK_TO_EMAIL"
    )
    feedback_rate_limit_max: int = Field(
        default=5, alias="FEEDBACK_RATE_LIMIT_MAX"
    )
    feedback_rate_limit_window_seconds: int = Field(
        default=900, alias="FEEDBACK_RATE_LIMIT_WINDOW_SECONDS"
    )

    # --- Gemini API ---
    gemini_api_key: str = Field(..., alias="GEMINI_API_KEY")

    # --- Auth (JWT) ---
    jwt_secret_key: str = Field(..., alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    jwt_access_token_expire_minutes: int = Field(
        default=1440, alias="JWT_ACCESS_TOKEN_EXPIRE_MINUTES"
    )

    # --- CORS ---
    cors_origins: str = Field(
        default="http://localhost:5173",
        alias="CORS_ORIGINS",
        validation_alias="CORS_ORIGINS",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a list."""
        import os
        # Fallback: read directly from env if pydantic didn't pick it up
        raw = os.environ.get("CORS_ORIGINS", self.cors_origins)
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    # --- Embedding Config ---
    embedding_model: str = "models/gemini-embedding-001"
    embedding_dimension: int = 3072

    # --- LLM Config ---
    llm_model: str = "gemini-3.5-flash-lite"
    llm_fast_model: str = "gemini-flash-lite-latest"
    llm_fallback_models: list[str] = [
        "gemini-flash-lite-latest",
        "gemini-3-flash-preview",
    ]
    llm_max_output_tokens: int = 4096
    llm_temperature: float = 0.7

    # --- Retrieval Config ---
    retrieval_top_k: int = 8
    context_token_budget: int = 6000

    # --- Phase 2: File Upload Config ---
    max_file_size_bytes: int = 10 * 1024 * 1024  # 10MB
    supabase_storage_bucket: str = "project-files"
    file_chunk_size_tokens: int = 500
    file_chunk_overlap_tokens: int = 100
    allowed_file_extensions: str = (
        ".txt,.md,.pdf,.docx,.pptx,.py,.js,.ts,.jsx,.tsx,.json,.csv,.yaml,.yml,.toml,"
        ".html,.css,.sql,.sh,.go,.java,.rs,.c,.cpp,.h,.xml,.env.example,"
        ".gitignore,.dockerfile,.makefile,.cfg,.ini,.log,.r,.rb,.php,.swift,.kt"
    )

    @property
    def allowed_extensions_list(self) -> list[str]:
        """Parse allowed file extensions into a list."""
        return [ext.strip() for ext in self.allowed_file_extensions.split(",") if ext.strip()]

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore",
    }


@lru_cache()
def get_settings() -> Settings:
    """Cached settings singleton — loaded once, reused everywhere."""
    return Settings()
