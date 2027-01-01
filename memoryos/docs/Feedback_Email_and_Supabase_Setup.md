# MemoryOS — Feedback System: Supabase & Live Email Setup Guide

This guide documents the database migration, Row Level Security (RLS) configuration, and Resend email notification setup for MemoryOS Phase 3 feedback alerts to **`support.memoryos@gmail.com`**.

---

## 1. Database & Supabase RLS Setup (Applied via Alembic)

The `feedback` and `memory_conflicts` tables are managed through Alembic revision `c4f8a3d2e615` ([`memoryos/backend/alembic/versions/c4f8a3d2e615_add_phase3_self_healing_and_feedback_tables.py`](../backend/alembic/versions/c4f8a3d2e615_add_phase3_self_healing_and_feedback_tables.py)):

```bash
cd memoryos/backend
.\venv\Scripts\python.exe -m alembic upgrade head
```

### Key Schema & Privacy Guarantees
- `user_id` (`UUID`, nullable, `ON DELETE SET NULL`) — derived exclusively from a verified JWT on the backend; unauthenticated `LoginPage` / `RegisterPage` submissions store `NULL`.
- `project_id` (`UUID`, nullable, `ON DELETE SET NULL`) + `project_name` snapshot — backend verifies `Project.owner_id == user_id` before attaching a project, and retains feedback even if the project or user is later deleted.
- `status` defaults to `'New'`.
- `notification_status` tracks `'Pending'`, `'Sent'`, or `'Failed'` without rolling back the database row if email delivery fails.
- **Supabase Row Level Security (RLS):** Migration `c4f8a3d2e615` executes:
  ```sql
  ALTER TABLE feedback ENABLE ROW LEVEL SECURITY;
  ```
  Because no public `anon` or PostgREST policies are added, untrusted frontend requests using `SUPABASE_ANON_KEY` cannot read or modify `feedback` rows directly via Supabase's Data API.

---

## 2. Enabling Live Email Alerts to `support.memoryos@gmail.com` (Resend)

MemoryOS sends feedback alerts via Resend's HTTPS REST API (`https://api.resend.com/emails`) using the backend `httpx` client (`app/services/feedback_email.py`), with the submitter's email set as `Reply-To`.

### Option A — Free Sandbox Setup (Zero Custom Domain Needed, ~2 Minutes)
1. Go to [https://resend.com](https://resend.com) and **sign up using `support.memoryos@gmail.com`**.
   > Why use `support.memoryos@gmail.com` as your Resend account email? On Resend's free sandbox sender (`onboarding@resend.dev`), Resend restricts delivery strictly to your own Resend account email (sending to a different email without a verified domain returns HTTP `403`). Signing up with `support.memoryos@gmail.com` allows immediate live alerts to `support.memoryos@gmail.com` with no custom domain required.
2. In Resend Dashboard → **API Keys** → **Create API Key** (permission: **Sending access**), copy your `re_...` key.
3. Add these environment variables:
   - **Locally (`memoryos/backend/.env`):**
     ```env
     RESEND_API_KEY=re_your_copied_api_key
     FEEDBACK_FROM_EMAIL=MemoryOS Feedback <onboarding@resend.dev>
     FEEDBACK_TO_EMAIL=support.memoryos@gmail.com
     ```
   - **Production (Railway → Service → Variables):**
     - `RESEND_API_KEY` = `re_your_copied_api_key`
     - `FEEDBACK_FROM_EMAIL` = `MemoryOS Feedback <onboarding@resend.dev>`
     - `FEEDBACK_TO_EMAIL` = `support.memoryos@gmail.com`
4. Redeploy / restart the backend and verify `GET /api/v1/health` reports `"feedback_email": "configured"`.

### Option B — Custom Domain Setup (Optional Future Step)
If you later want alerts sent from a branded address (or forwarded to additional recipients):
1. Open **Resend Dashboard → Domains → Add Domain**.
2. Add the **SPF**, **DKIM**, and **DMARC** DNS records provided by Resend at your DNS registrar.
3. Once verified, update `FEEDBACK_FROM_EMAIL=MemoryOS Feedback <feedback@yourdomain.com>`.

---

## 3. Verifying End-to-End Email Delivery

Once `RESEND_API_KEY` is added:
1. Open `/login` (`Contact / Feedback`), `/register` (`Need help with something? ↗`), or any signed-in page in MemoryOS.
2. Submit a test message.
3. Expected response/UI:
   - Title: **`Thank you for your feedback!`**
   - Database row updated to `notification_status = 'Sent'`
   - Email arrives at **`support.memoryos@gmail.com`** with subject `[MemoryOS] New Feedback — ...` and `Reply-To` pointing to the submitter.
4. Any earlier submissions saved while `RESEND_API_KEY` was unconfigured (`notification_status = 'Failed'`) remain preserved in Supabase and are picked up by `memoryos.retry_failed_feedback_emails` in `app/worker.py`.
