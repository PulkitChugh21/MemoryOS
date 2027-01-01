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
    knowledge_gap_hint: Optional[str] = None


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
    version: str = "0.3.0"
    phase: int = 3
    services: dict[str, str] = {}  # service_name → "connected" | "error"


# ===========================
# Self-Healing Memory Schemas (Phase 3)
# ===========================

class ConflictFactSummary(BaseModel):
    """Compact view of one fact participating in a detected conflict."""
    id: UUID
    fact_type: str
    key: str
    value: str
    confidence: float
    is_stale: bool
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConflictResponse(BaseModel):
    """A detected memory conflict with both conflicting facts."""
    id: UUID
    project_id: UUID
    conflict_type: str
    description: str
    resolution: Optional[str] = None
    status: str
    detected_at: datetime
    resolved_at: Optional[datetime] = None
    fact_a: Optional[ConflictFactSummary] = None
    fact_b: Optional[ConflictFactSummary] = None


class ConflictListResponse(BaseModel):
    conflicts: list[ConflictResponse]
    total: int


class ConflictResolveRequest(BaseModel):
    """User resolution action for a conflict."""
    action: str = Field(..., pattern="^(keep_a|keep_b|dismiss|update)$")
    merged_value: Optional[str] = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def validate_merged_value(self):
        if self.action == "update" and not (self.merged_value and self.merged_value.strip()):
            raise ValueError("Please enter the updated fact value when choosing Update.")
        return self


class KnowledgeGapItem(BaseModel):
    """Proactive gap detected in a project's memory."""
    topic: str
    question: str
    reason: str
    severity: str = "medium"  # low | medium | high


class MemoryHealthResponse(BaseModel):
    """Project memory health scores, counts, and detected gaps."""
    project_id: UUID
    health_score: int
    coverage_score: int
    freshness_percentage: int
    total_facts: int
    fresh_facts: int
    stale_facts: int
    unresolved_conflicts: int
    total_episodes: int
    compressed_episodes: int
    knowledge_gaps: list[KnowledgeGapItem] = Field(default_factory=list)
    last_checked_at: datetime


class SelfHealRunResponse(BaseModel):
    """Summary returned after a Phase 3 self-healing sweep."""
    project_id: UUID
    conflicts_detected: int = 0
    facts_marked_stale: int = 0
    episodes_consolidated: int = 0
    gaps_found: int = 0
    health: MemoryHealthResponse


# ===========================
# Feedback System Schemas (Phase 3)
# ===========================

ALLOWED_FEEDBACK_TYPES = {
    "Bug / Technical Issue",
    "Feature Request",
    "UI / UX Suggestion",
    "General Feedback",
    "Other",
}

ALLOWED_SOURCE_PAGES = {
    "LoginPage",
    "RegisterPage",
    "ProjectsPage",
    "ChatPage",
    "FilesPage",
    "TimelinePage",
    "HealthPage",
    "FeedbackPage",
}


def _clean_text_field(val: str) -> str:
    """Trim whitespace and strip unsafe ASCII control characters (keeping newlines/tabs)."""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", val or "")
    return cleaned.strip()


class FeedbackCreate(BaseModel):
    """Validated user feedback / bug report submission."""
    email: EmailStr
    feedback_type: str
    subject: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=10, max_length=4000)
    source_page: str
    project_id: Optional[UUID] = None
    website: Optional[str] = Field(default="", max_length=200)  # Honeypot trap

    @field_validator("email", mode="before")
    @classmethod
    def validate_feedback_email(cls, v: str) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("Please enter a valid email address.")
        cleaned = v.strip().lower()
        try:
            info = validate_email(cleaned, check_deliverability=False)
            return info.normalized.lower()
        except EmailNotValidError:
            raise ValueError("Please enter a valid email address.")

    @field_validator("feedback_type", mode="before")
    @classmethod
    def validate_feedback_type(cls, v: str) -> str:
        cleaned = _clean_text_field(str(v or ""))
        if cleaned not in ALLOWED_FEEDBACK_TYPES:
            raise ValueError("Please choose a valid feedback type.")
        return cleaned

    @field_validator("source_page", mode="before")
    @classmethod
    def validate_source_page(cls, v: str) -> str:
        cleaned = _clean_text_field(str(v or ""))
        if cleaned not in ALLOWED_SOURCE_PAGES:
            raise ValueError("Unsupported feedback source page.")
        return cleaned

    @field_validator("subject", mode="before")
    @classmethod
    def validate_subject(cls, v: str) -> str:
        cleaned = _clean_text_field(str(v or ""))
        if not cleaned:
            raise ValueError("Subject is required.")
        if len(cleaned) < 3:
            raise ValueError("Subject must be at least 3 characters long.")
        if len(cleaned) > 200:
            raise ValueError("Subject cannot exceed 200 characters.")
        return cleaned

    @field_validator("description", mode="before")
    @classmethod
    def validate_description(cls, v: str) -> str:
        cleaned = _clean_text_field(str(v or ""))
        if not cleaned:
            raise ValueError("Please describe your feedback.")
        if len(cleaned) < 10:
            raise ValueError("Please provide at least 10 characters describing your feedback.")
        if len(cleaned) > 4000:
            raise ValueError("Your description exceeds the allowed length (4000 characters max).")
        return cleaned


class FeedbackSubmitResponse(BaseModel):
    """Response distinguishing saved+sent vs saved+email-failed safely."""
    id: UUID
    status: str
    notification_status: str
    email_sent: bool
    title: str
    message: str
    created_at: datetime


class FeedbackUserItem(BaseModel):
    """Authenticated user's own submitted feedback summary."""
    id: UUID
    feedback_type: str
    subject: str
    source_page: str
    project_name: Optional[str] = None
    status: str
    notification_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FeedbackUserListResponse(BaseModel):
    items: list[FeedbackUserItem]
    total: int

