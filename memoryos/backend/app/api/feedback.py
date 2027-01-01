"""
MemoryOS Backend — Feedback & Issue Reporting API Routes (Phase 3)
- POST /api/v1/feedback (public & authenticated via optional Bearer JWT)
- GET  /api/v1/feedback/mine (authenticated user's own submissions only)
DB persistence and Resend email delivery are decoupled so valid submissions are
never lost or rolled back if email sending fails or Resend is unconfigured.
"""

import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import get_current_user_id, get_optional_current_user_id
from app.db.models import Feedback, Project
from app.db.session import get_session_factory, run_readonly
from app.schemas import (
    ErrorResponse,
    FeedbackCreate,
    FeedbackSubmitResponse,
    FeedbackUserItem,
    FeedbackUserListResponse,
)
from app.services.feedback_email import send_feedback_notification_email
from app.services.rate_limit import (
    check_feedback_rate_limit,
    is_duplicate_feedback_submission,
)

logger = get_logger("api.feedback")
router = APIRouter(prefix="/feedback", tags=["Feedback"])


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@router.post(
    "",
    response_model=FeedbackSubmitResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        409: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
async def submit_feedback(
    payload: FeedbackCreate,
    request: Request,
    user_id: Optional[str] = Depends(get_optional_current_user_id),
):
    """
    Submit user feedback, bug report, or help request.
    Derives user_id strictly from JWT when authenticated; checks project ownership
    when project_id is provided; applies honeypot & IP rate limiting; persists DB
    record before attempting email delivery.
    """
    # 1. Honeypot spam protection
    if payload.website and payload.website.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": {
                    "code": "SPAM_DETECTED",
                    "message": "Your submission could not be accepted.",
                    "details": {},
                }
            },
        )

    # 2. IP rate limiting
    client_ip = _extract_client_ip(request)
    allowed, _ = check_feedback_rate_limit(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "error": {
                    "code": "RATE_LIMITED",
                    "message": "Too many feedback submissions from your network. Please wait a few minutes and try again.",
                    "details": {},
                }
            },
        )

    # 3. Duplicate submission protection
    if is_duplicate_feedback_submission(payload.email, payload.subject, payload.description):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": {
                    "code": "DUPLICATE_FEEDBACK",
                    "message": "This exact feedback was already submitted moments ago. Please wait before resending.",
                    "details": {},
                }
            },
        )

    # 4. Verify user & optional project ownership
    parsed_user_id: Optional[uuid.UUID] = None
    if user_id:
        try:
            parsed_user_id = uuid.UUID(user_id)
        except ValueError:
            parsed_user_id = None

    verified_project_id: Optional[uuid.UUID] = None
    verified_project_name: Optional[str] = None
    if payload.project_id is not None:
        if parsed_user_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail={
                    "error": {
                        "code": "PROJECT_AUTH_REQUIRED",
                        "message": "Sign in is required to attach a specific project to feedback.",
                        "details": {},
                    }
                },
            )

        async def _verify_project(db: AsyncSession):
            res = await db.execute(
                select(Project).where(
                    Project.id == payload.project_id,
                    Project.owner_id == parsed_user_id,
                    Project.status != "deleted",
                )
            )
            return res.scalar_one_or_none()

        project = await run_readonly(_verify_project)
        if not project:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={
                    "error": {
                        "code": "PROJECT_NOT_FOUND",
                        "message": "The selected project was not found or you do not have access to it.",
                        "details": {},
                    }
                },
            )
        verified_project_id = project.id
        verified_project_name = project.name

    # 5. Persist submission first in an independent transaction (never lost if email fails)
    factory = get_session_factory()
    feedback_row: Optional[Feedback] = None
    try:
        async with factory() as db:
            feedback_row = Feedback(
                id=uuid.uuid4(),
                user_id=parsed_user_id,
                project_id=verified_project_id,
                project_name=verified_project_name,
                email=str(payload.email),
                feedback_type=payload.feedback_type,
                subject=payload.subject,
                description=payload.description,
                source_page=payload.source_page,
                status="New",
                notification_status="Pending",
            )
            db.add(feedback_row)
            await db.commit()
            await db.refresh(feedback_row)
    except Exception as exc:
        logger.error(
            "feedback_db_save_failed",
            source_page=payload.source_page,
            error=str(exc)[:180],
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error": {
                    "code": "FEEDBACK_SAVE_FAILED",
                    "message": "Something went wrong while submitting your feedback. Please check your connection and try again.",
                    "details": {},
                }
            },
        )

    # 6. Trigger Resend notification email independently
    email_sent, err_summary = await send_feedback_notification_email(feedback_row)
    final_notif_status = "Sent" if email_sent else "Failed"

    try:
        async with factory() as db:
            res = await db.execute(select(Feedback).where(Feedback.id == feedback_row.id))
            persisted = res.scalar_one_or_none()
            if persisted:
                persisted.notification_status = final_notif_status
                persisted.notification_error = err_summary
                await db.commit()
    except Exception as update_exc:
        logger.warning(
            "feedback_notif_status_update_failed",
            feedback_id=str(feedback_row.id),
            error=str(update_exc)[:150],
        )

    if email_sent:
        return FeedbackSubmitResponse(
            id=feedback_row.id,
            status=feedback_row.status,
            notification_status="Sent",
            email_sent=True,
            title="Thank you for your feedback!",
            message=(
                "Your feedback has been successfully submitted. "
                "We appreciate you taking the time to help improve MemoryOS."
            ),
            created_at=feedback_row.created_at,
        )

    return FeedbackSubmitResponse(
        id=feedback_row.id,
        status=feedback_row.status,
        notification_status="Failed",
        email_sent=False,
        title="Your feedback has been received!",
        message=(
            "Your feedback has been safely saved, but we couldn't send the notification "
            "email at the moment. Your submission is still recorded. "
            "Thank you for helping us improve MemoryOS."
        ),
        created_at=feedback_row.created_at,
    )


@router.get(
    "/mine",
    response_model=FeedbackUserListResponse,
)
async def list_my_feedback(
    limit: int = Query(default=20, ge=1, le=100),
    user_id: str = Depends(get_current_user_id),
):
    """Return ONLY the authenticated user's own feedback submissions."""
    uid = uuid.UUID(user_id)

    async def _fetch(db: AsyncSession):
        res = await db.execute(
            select(Feedback)
            .where(Feedback.user_id == uid)
            .order_by(Feedback.created_at.desc())
            .limit(limit)
        )
        rows = list(res.scalars().all())
        count_res = await db.execute(
            select(func.count(Feedback.id)).where(Feedback.user_id == uid)
        )
        total = int(count_res.scalar() or 0)
        return rows, total

    rows, total = await run_readonly(_fetch)
    return FeedbackUserListResponse(
        items=[FeedbackUserItem.model_validate(r) for r in rows],
        total=total,
    )
