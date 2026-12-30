"""
MemoryOS Backend — Pydantic Schemas
Request/response models for Phase 1 + Phase 2 API endpoints.
Standard error shape enforced per Rules.md §3.
"""

from datetime import datetime
import os
import re
from typing import Any, Optional
from uuid import UUID

from email_validator import EmailNotValidError, EmailUndeliverableError, validate_email
from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


# ===========================
# Error Response (Rules.md §3)
# ===========================

class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = {}


class ErrorResponse(BaseModel):
    error: ErrorDetail


# ===========================
# Auth Schemas & Validators
# ===========================

def _validate_strong_password(password: str) -> str:
    """Enforce password complexity rules consistently across registration & reset."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"[0-9]", password):
        raise ValueError("Password must contain at least one number.")
    return password


def _validate_deliverable_email(email: str) -> str:
    """Normalize email and check DNS/MX deliverability when network allows."""
    cleaned = email.strip().lower()
    skip_dns = os.environ.get("SKIP_EMAIL_DELIVERABILITY_CHECK", "").lower() == "true"
    try:
        info = validate_email(cleaned, check_deliverability=not skip_dns)
        return info.normalized.lower()
    except EmailUndeliverableError as e:
        msg = str(e).lower()
        # Reject genuinely nonexistent / non-accepting domains; ignore transient DNS timeouts
        if "timed out" in msg or "temporary" in msg or "no nameservers" in msg:
            return cleaned
        raise ValueError("Please enter a real email address — this domain cannot receive email.")
    except EmailNotValidError as e:
        raise ValueError(f"Please enter a valid email address: {e}")


class UserRegister(BaseModel):
    email: EmailStr
    name: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def validate_email_deliverable(cls, v: str) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Please enter your email address.")
        return _validate_deliverable_email(v)

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, v: str) -> str:
        if not isinstance(v, str) or len(v.strip()) < 2:
            raise ValueError("Name must be at least 2 characters.")
        return v.strip()

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_strong_password(v)


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Please enter your email address.")
        return v.strip().lower()


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserResponse"


class UserResponse(BaseModel):
    id: UUID
    email: str
    name: str
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class UserUpdate(BaseModel):
    """Partial update for user profile."""
    name: Optional[str] = Field(None, min_length=2, max_length=255)
    email: Optional[EmailStr] = None

    @field_validator("name", mode="before")
    @classmethod
    def validate_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        if not isinstance(v, str) or len(v.strip()) < 2:
            raise ValueError("Name must be at least 2 characters.")
        return v.strip()

    @field_validator("email", mode="before")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _validate_deliverable_email(v)


class ChangePassword(BaseModel):
    """Change password request."""
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, v: str) -> str:
        return _validate_strong_password(v)


# ===========================
# Project Schemas
# ===========================

class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field(default="", max_length=2000)
    tech_stack: list[str] = Field(default_factory=list)
    project_type: str = Field(
        default="software_dev",
        pattern="^(software_dev|research|business)$",
    )


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = Field(None, max_length=2000)
    tech_stack: Optional[list[str]] = None
    project_type: Optional[str] = Field(
        None, pattern="^(software_dev|research|business)$"
    )
    status: Optional[str] = Field(
        None, pattern="^(active|archived)$"
    )


class ProjectResponse(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    description: str
    tech_stack: list[str]
    project_type: str
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProjectSearchSnippet(BaseModel):
    """Excerpt explaining where a search keyword matched inside a project."""
    source_type: str  # metadata | tech_stack | fact | episode | file
    label: str
    snippet: str
    timestamp: Optional[datetime] = None


class ProjectSearchHit(BaseModel):
    """Project search result with relevance score, counts, and snippets."""
    project: ProjectResponse
    score: float
    match_counts: dict[str, int] = Field(default_factory=dict)
    matches: list[ProjectSearchSnippet] = Field(default_factory=list)


class ProjectSearchResponse(BaseModel):
    """Response for cross-project keyword search scoped to the current user."""
    query: str
    terms: list[str]
    results: list[ProjectSearchHit]
    total: int


class ProjectListResponse(BaseModel):
    projects: list[ProjectResponse]
    total: int


class CrossProjectMatch(BaseModel):
    """Matched prior project metadata surfaced during targeted chat recall."""
    project_id: UUID
    project_name: str
    match_sources: list[str] = Field(default_factory=list)
    snippet: str = ""


# ===========================
# Chat Schemas
# ===========================

class ChatFileAttachment(BaseModel):
    """Metadata for a file shared inside a chat message."""
    id: UUID
    filename: str
    size_bytes: int = 0
    version: int = 1
    chunk_count: int = 0
    facts_extracted: int = 0
    mime_type: str = "application/octet-stream"


class ChatMessage(BaseModel):
    """User's chat message to a project (text and/or attached files)."""
    message: str = Field(default="", max_length=32000)
    session_id: Optional[UUID] = None  # Optional: continue existing session
    attachments: list[ChatFileAttachment] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_message_or_attachments(self):
        if not self.message.strip() and not self.attachments:
            raise ValueError("Please enter a message or attach at least one file.")
        return self


class ChatResponse(BaseModel):
    """Full chat response (non-streaming fallback)."""
    response: str
    session_id: UUID
    sources_used: int = 0  # How many memory chunks were retrieved
    attachments: list[ChatFileAttachment] = Field(default_factory=list)
    recalled_projects: list[CrossProjectMatch] = Field(default_factory=list)


# ===========================
# Memory Schemas
# ===========================

class EpisodeResponse(BaseModel):
    id: UUID
    session_id: UUID
    role: str
    content: str
    confidence: float
    token_count: int
    created_at: datetime
    attachments: list[ChatFileAttachment] = Field(default_factory=list)
    recalled_projects: list[CrossProjectMatch] = Field(default_factory=list)

    model_config = {"from_attributes": True}


class EpisodeListResponse(BaseModel):
    episodes: list[EpisodeResponse]
    total: int


class SessionListResponse(BaseModel):
    """List of unique sessions for a project."""
    sessions: list[dict[str, Any]]  # [{session_id, first_message, created_at, turn_count}]
    total: int


# ===========================
# Fact Schemas (Phase 2)
# ===========================

class FactResponse(BaseModel):
    """A single structured fact from memory."""
    id: UUID
    project_id: UUID
    fact_type: str
    key: str
    value: str
    source: str
    confidence: float
    is_stale: bool
    ttl_days: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FactListResponse(BaseModel):
    facts: list[FactResponse]
    total: int


# ===========================
# File Schemas (Phase 2)
# ===========================

class FileResponse(BaseModel):
    """Metadata for an uploaded file."""
    id: UUID
    project_id: UUID
    filename: str
    mime_type: str
    size_bytes: int
    version: int
    chunk_count: int
    is_current: bool
    diff_summary: Optional[str] = None
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class FileListResponse(BaseModel):
    files: list[FileResponse]
    total: int


class FileVersionResponse(BaseModel):
    """Version history entry for a file."""
    id: UUID
    version: int
    size_bytes: int
    chunk_count: int
    diff_summary: Optional[str] = None
    uploaded_at: datetime

    model_config = {"from_attributes": True}


class FileUploadResponse(BaseModel):
    """Response after file upload."""
    file: FileResponse
    facts_extracted: int = 0
    chunks_embedded: int = 0
    is_new_version: bool = False
    diff_summary: Optional[str] = None


# ===========================
# Timeline Schemas (Phase 2)
# ===========================

class TimelineEvent(BaseModel):
    """A single event in the project memory timeline."""
    event_type: str  # "conversation" | "file_upload" | "file_update" | "fact_extracted"
    event_id: UUID
    title: str
    description: str = ""
    timestamp: datetime
    metadata: dict[str, Any] = {}


class TimelineResponse(BaseModel):
    events: list[TimelineEvent]
    total: int


# ===========================
# Health Schemas
# ===========================

class HealthResponse(BaseModel):
    status: str = "ok"
    version: str = "0.2.0"
    phase: int = 2
    services: dict[str, str] = {}  # service_name → "connected" | "error"

