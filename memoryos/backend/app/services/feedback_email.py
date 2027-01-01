"""
MemoryOS Backend — Resend Feedback Email Notification Service (Phase 3)
Uses Resend HTTPS REST API via existing httpx dependency (zero extra SDK needed).
Escapes all untrusted user input and preserves saved feedback records even when
email delivery fails or RESEND_API_KEY is not configured.
"""

import html
from datetime import datetime, timezone
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import Feedback

logger = get_logger("services.feedback_email")

RESEND_EMAILS_URL = "https://api.resend.com/emails"


def _build_email_payload(feedback: Feedback) -> dict:
    settings = get_settings()
    ts_str = (feedback.created_at or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime(
        "%Y-%m-%d %H:%M:%S UTC"
    )
    project_display = (
        f"{feedback.project_name} ({feedback.project_id})"
        if feedback.project_id and feedback.project_name
        else (str(feedback.project_id) if feedback.project_id else "None")
    )

    safe_id = html.escape(str(feedback.id), quote=True)
    safe_type = html.escape(feedback.feedback_type, quote=True)
    safe_email = html.escape(feedback.email, quote=True)
    safe_subject = html.escape(feedback.subject, quote=True)
    safe_desc = html.escape(feedback.description, quote=True).replace("\n", "<br/>")
    safe_page = html.escape(feedback.source_page, quote=True)
    safe_project = html.escape(project_display, quote=True)
    safe_ts = html.escape(ts_str, quote=True)

    html_body = f"""
    <div style="font-family: Inter, Arial, sans-serif; background:#020916; color:#f5f7ff; padding:24px; border-radius:12px; border:1px solid #1d4294; max-width:640px;">
      <div style="margin-bottom:16px; border-bottom:1px solid #1c3266; padding-bottom:12px;">
        <h2 style="margin:0; color:#6cb6ff; font-size:20px;">MemoryOS — New User Feedback</h2>
        <p style="margin:4px 0 0; color:#b8c4e0; font-size:13px;">Submission ID: {safe_id}</p>
      </div>
      <table style="width:100%; border-collapse:collapse; font-size:14px; margin-bottom:16px;">
        <tr><td style="padding:6px 0; color:#b8c4e0; width:140px;"><strong>Type:</strong></td><td style="padding:6px 0; color:#d6b8e0;">{safe_type}</td></tr>
        <tr><td style="padding:6px 0; color:#b8c4e0;"><strong>From:</strong></td><td style="padding:6px 0; color:#f5f7ff;">{safe_email}</td></tr>
        <tr><td style="padding:6px 0; color:#b8c4e0;"><strong>Source Page:</strong></td><td style="padding:6px 0; color:#f5f7ff;">{safe_page}</td></tr>
        <tr><td style="padding:6px 0; color:#b8c4e0;"><strong>Project:</strong></td><td style="padding:6px 0; color:#f5f7ff;">{safe_project}</td></tr>
        <tr><td style="padding:6px 0; color:#b8c4e0;"><strong>Submitted At:</strong></td><td style="padding:6px 0; color:#f5f7ff;">{safe_ts}</td></tr>
      </table>
      <div style="background:#07122b; border:1px solid #1d356b; border-radius:10px; padding:16px;">
        <div style="font-weight:600; color:#67d5f7; margin-bottom:8px; font-size:15px;">{safe_subject}</div>
        <div style="color:#f5f7ff; font-size:14px; line-height:1.6;">{safe_desc}</div>
      </div>
      <p style="margin-top:16px; color:#b8c4e0; font-size:12px;">Reply directly to this email to respond to {safe_email}.</p>
    </div>
    """.strip()

    text_body = (
        f"MemoryOS — New Feedback\n"
        f"Feedback ID: {feedback.id}\n"
        f"Type: {feedback.feedback_type}\n"
        f"From: {feedback.email}\n"
        f"Source Page: {feedback.source_page}\n"
        f"Project: {project_display}\n"
        f"Submitted At: {ts_str}\n\n"
        f"Subject: {feedback.subject}\n\n"
        f"{feedback.description}\n"
    )

    return {
        "from": settings.feedback_from_email,
        "to": [settings.feedback_to_email],
        "reply_to": [feedback.email],
        "subject": f"[MemoryOS] New Feedback — {feedback.feedback_type}: {feedback.subject[:100]}",
        "html": html_body,
        "text": text_body,
    }


async def send_feedback_notification_email(feedback: Feedback) -> tuple[bool, Optional[str]]:
    """
    Deliver feedback alert email via Resend REST API.
    Returns (sent_ok, error_summary) without throwing exceptions.
    """
    settings = get_settings()
    if not settings.resend_api_key.strip():
        logger.warning(
            "feedback_email_skipped_no_api_key",
            feedback_id=str(feedback.id),
            to=settings.feedback_to_email,
        )
        return False, "RESEND_API_KEY is not configured."

    payload = _build_email_payload(feedback)
    headers = {
        "Authorization": f"Bearer {settings.resend_api_key.strip()}",
        "Content-Type": "application/json",
    }

    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.post(RESEND_EMAILS_URL, json=payload, headers=headers)
        if 200 <= resp.status_code < 300:
            logger.info(
                "feedback_email_sent",
                feedback_id=str(feedback.id),
                feedback_type=feedback.feedback_type,
                source_page=feedback.source_page,
            )
            return True, None

        err_msg = f"Resend HTTP {resp.status_code}: {resp.text[:220]}"
        logger.warning(
            "feedback_email_rejected",
            feedback_id=str(feedback.id),
            status_code=resp.status_code,
        )
        return False, err_msg[:480]
    except Exception as e:
        err_msg = f"Email transport error: {type(e).__name__}"
        logger.warning(
            "feedback_email_exception",
            feedback_id=str(feedback.id),
            error=str(e)[:180],
        )
        return False, err_msg


async def retry_failed_feedback_notifications(
    db: AsyncSession,
    limit: int = 20,
) -> dict:
    """Retry unsent feedback email alerts when Resend becomes available."""
    res = await db.execute(
        select(Feedback)
        .where(Feedback.notification_status.in_(["Failed", "Pending"]))
        .order_by(Feedback.created_at.asc())
        .limit(limit)
    )
    rows = list(res.scalars().all())
    attempted = len(rows)
    sent = 0
    still_failed = 0

    for fb in rows:
        ok, err = await send_feedback_notification_email(fb)
        if ok:
            fb.notification_status = "Sent"
            fb.notification_error = None
            sent += 1
        else:
            fb.notification_status = "Failed"
            fb.notification_error = err
            still_failed += 1

    if attempted:
        await db.flush()

    return {"attempted": attempted, "sent": sent, "still_failed": still_failed}
