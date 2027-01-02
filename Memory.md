# MemoryOS — Project Memory

*This file is the project's own memory of itself. Update it after every
meaningful unit of work: what got finished, what's in progress right now,
and what's next. Keep it honest — this is exactly the discipline MemoryOS
itself is meant to enforce for its users, so it should not go stale.*

**Last updated:** 2027-01-02

---

## Current Status: ✅ Phase 3 — Self-Healing Memory & Feedback MVP: Complete & Pushed to GitHub (Deploying to Railway & Vercel)

**Frontend:** https://memory-os-gamma.vercel.app
**Backend:** https://memoryos-production-cf09.up.railway.app

## ✅ Completed

- [x] Master Blueprint reviewed and understood (source: `MemoryOS_Master_Blueprint.docx`)
- [x] Decided on build approach: fine-tune/extend existing models + build
      product layer on top, using Antigravity as the dev environment
- [x] Reviewed Azure student credits ($100) — decided to keep the
      blueprint's original free-tier stack (Railway/Vercel/Supabase/
      Qdrant/Upstash/Gemini) rather than forcing it onto Azure
- [x] Confirmed Antigravity (Google's Gemini-based agentic IDE) as the
      build tool
- [x] Blueprint split into phase-ready files for feeding to Antigravity
- [x] Core project docs created:
  - [x] `PRD.md` — what to build, target users, features, non-goals
  - [x] `Architecture.md` — system layers, data flow, folder structure, tech stack
  - [x] `Rules.md` — approved stack, hard boundaries, error handling, AI agent rules
  - [x] `Phases.md` — 5-phase build roadmap
  - [x] `Design.md` — color system, typography, the "Pulse" signature element
  - [x] `Memory.md` — this file
- [x] **Phase 1 Backend — Fully Built & Tested:**
  - [x] Project folder structure matching Architecture.md §6
  - [x] `requirements.txt` with all Phase 1 dependencies
  - [x] `core/config.py` — Pydantic Settings with validation_alias + os.environ fallback for Railway
  - [x] `core/security.py` — JWT creation/verification + bcrypt password hashing
  - [x] `core/logging.py` — structlog JSON logging for Railway
  - [x] `.env.example` — all Phase 1 env vars documented
  - [x] `db/models.py` — SQLAlchemy models: User, Project, MemoryEpisode
  - [x] `db/session.py` — async session factory with pool_pre_ping, 5-min recycle
  - [x] `schemas/__init__.py` — all Pydantic request/response models + UserUpdate, ChangePassword
  - [x] `memory/episodic.py` — Tier 1 episodic memory CRUD
  - [x] `memory/semantic.py` — Qdrant vector store with auto-recreate on dimension mismatch
  - [x] `memory/retrieval.py` — semantic retrieval with relevance*0.6+recency*0.4 re-ranking
  - [x] `llm/gemini_client.py` — Gemini API wrapper with retry+backoff + fast-fail on quota (60s timeout)
  - [x] `llm/embeddings.py` — Gemini gemini-embedding-001 (3072-dim) wrapper
  - [x] `llm/prompt_builder.py` — Master System Prompt with concise response rules + context assembly
  - [x] `api/auth.py` — /auth/register, /auth/login, /auth/me, PATCH /me, POST /change-password, DELETE /me
  - [x] `api/projects.py` — full CRUD (create, list, get, update, delete) with user isolation
  - [x] `api/chat.py` — core chat loop with short-lived DB sessions + SSE streaming
  - [x] `api/memory.py` — episodes, sessions, stats read endpoints
  - [x] `api/health.py` — health check + /health/debug diagnostic endpoint
  - [x] `main.py` — FastAPI app with CORS (hardcoded + regex), lifecycle, global error handler
  - [x] Alembic configured and initial migration applied to Supabase
- [x] **Phase 1 Frontend — Fully Built & Polished:**
  - [x] Vite + React 18 + TypeScript project initialized
  - [x] Premium "Synaptic Recall v2" design system in `index.css`:
    - Animated gradient backgrounds with floating orbs
    - Grid pattern overlay for depth
    - Glassmorphism cards with hover glow + top-line accent
    - Premium buttons with shine effects
    - Modal system (overlay + card + animations)
    - Badges, stat cards, tech tags
    - Markdown content styles for AI responses
    - KaTeX CSS for math notation rendering
  - [x] `api/client.ts` — Axios client with JWT interceptors, 60s timeout, user management methods
  - [x] `store/authStore.ts` — Zustand auth state management
  - [x] `store/chatStore.ts` — Zustand chat state with retry logic (2 retries, exponential backoff)
  - [x] `pages/LoginPage.tsx` — split-screen layout with hero section + glassmorphism form
  - [x] `pages/RegisterPage.tsx` — matching split-screen with feature highlights
  - [x] `pages/ProjectsPage.tsx` — project grid with:
    - Edit (✏️) and Delete (🗑️) buttons per card
    - Rename modal, delete confirmation modal
    - User profile dropdown (avatar + name → settings/logout)
    - Profile settings modal (update name/email, change password, delete account)
  - [x] `pages/ChatPage.tsx` — chat with:
    - ReactMarkdown + remark-gfm + remark-math + rehype-katex
    - Animated thinking indicator with cycling status messages while AI generates
    - User/assistant avatars
    - Combined input bar (input + send button in one container)
    - Glass sidebar with memory stats
  - [x] `App.tsx` — React Router v6 + protected routes
- [x] **External Services Connected:**
  - [x] Supabase PostgreSQL — tables created via Alembic migration (using connection pooler URL)
  - [x] Qdrant Cloud — collection auto-created per project (3072-dim)
  - [x] Gemini API — gemini-3-flash-preview (LLM) + gemini-embedding-001 (embeddings)
- [x] **Production Deployed & Working:**
  - [x] Backend on Railway (Nixpacks builder, auto-deploy from GitHub)
  - [x] Frontend on Vercel (auto-deploy from GitHub)
  - [x] CORS fixed: hardcoded origins + allow_origin_regex for *.vercel.app
  - [x] Database connection fixed: switched from direct Supabase URL to connection pooler
  - [x] /health/debug diagnostic endpoint for troubleshooting
  - [x] Auth (login/register) working on production
  - [x] Chat working with concise responses and markdown rendering
  - [x] Project CRUD (create, rename, delete) working
  - [x] User management (update profile, change password, delete account) working
  - [x] Git security audit: .gitignore hardened for .env.*, binary files, build artifacts
- [x] **Phase 2 Backend — Fully Built:**
  - [x] `db/models.py` — added `MemoryFact` and `ProjectFile` SQLAlchemy models
  - [x] Alembic migration `b3e7f2a1c504` — `memory_facts` + `project_files` tables with indexes
  - [x] `schemas/__init__.py` — added Pydantic schemas for facts, files, and timeline
  - [x] `memory/structured.py` — facts CRUD: store, query by type/key, search, update, mark stale, count
  - [x] `llm/fact_extractor.py` — Gemini-based fact extraction from conversations (decision, preference, entity, tech_stack, goal, milestone, open_question)
  - [x] `memory/bm25_search.py` — BM25 keyword search using rank-bm25 (pure Python, no external service)
  - [x] `memory/retrieval.py` — upgraded to hybrid search: semantic (Qdrant) + BM25 fused via RRF (k=60), re-ranked by rrf_score * 0.5 + recency * 0.3 + source_type_boost * 0.2
  - [x] `core/config.py` — added file upload config: 10MB max, allowed extensions, chunk size (500 tokens), overlap (100 tokens)
  - [x] `memory/file_processor.py` — file ingestion pipeline: parse → chunk → embed → store in Supabase Storage + Qdrant, with version tracking and diff summary
  - [x] `api/files.py` — file upload, download, list, delete, version history endpoints
  - [x] `main.py` — registered files router
  - [x] `api/chat.py` — integrated hybrid search, structured facts in context, non-blocking fact extraction after each response
  - [x] `llm/prompt_builder.py` — added structured facts section to prompt (high-confidence project knowledge)
  - [x] `api/memory.py` — added facts listing, fact detail, timeline, and updated stats with fact/file counts
  - [x] `requirements.txt` — added rank-bm25==0.2.2 and supabase==2.15.2
- [x] **Phase 2 Frontend — Fully Built:**
  - [x] `api/client.ts` — added `filesApi` (upload, list, get, download, delete, versions, diff) and `factsApi` (list, get) + timeline endpoint
  - [x] `pages/FilesPage.tsx` — drag-and-drop file upload, file list with version badges, delete with confirmation
  - [x] `pages/TimelinePage.tsx` — chronological memory timeline with filter chips (All/Conversations/Files/Facts)
  - [x] `pages/ChatPage.tsx` — added 📎 file upload button in input bar, facts sidebar showing extracted knowledge, navigation links to Files/Timeline pages, updated memory stats with facts/files counts
  - [x] `App.tsx` — added routes: `/files/:projectId`, `/timeline/:projectId`
  - [x] `index.css` — added Phase 2 CSS: upload zone, timeline nodes, filter chips, fact cards, file version badges, responsive adjustments
- [x] **Phase 2 Verification, Bug Fixes & Production Deploy (Dec 2026):**
  - [x] Applied Alembic migration `b3e7f2a1c504` to Supabase (`memory_facts` + `project_files` tables live; added PgBouncer `statement_cache_size=0` to `alembic/env.py`)
  - [x] Installed `rank-bm25==0.2.2` and `supabase==2.15.2` in local backend `venv`
  - [x] Fixed `models.py` (`lazy="select"`) and `session.py` rollback cleanup so existing users with projects never crash on auth
  - [x] Added backend schema validation (`UserRegister`, `UserUpdate`, `ChangePassword`): email DNS MX deliverability checks, password complexity rules, case-insensitive lookup
  - [x] Fixed Qdrant file chunk point IDs (`uuid5` UUID strings instead of invalid `file_..._0`), `chunk_text` overlap guard, `semantic.py` `filename` payload propagation, and BM25 file chunk indexing + fallback when embeddings fail
  - [x] Fixed Supabase Storage upload bug (skip eager `get_bucket`/`create_bucket` 409) with versioned storage paths (`{project_id}/v{version}/{filename}`) and real Gemini AI diff summaries between versions
  - [x] Updated Gemini client to `gemini-3.5-flash-lite` primary + `gemini-flash-lite-latest` fast/fallback chain (avoids 20 RPD quota failure on `gemini-3-flash-preview` and 120s gRPC retry hangs)
  - [x] Upgraded frontend: Download & Version History modal on `FilesPage.tsx`, Recent Sessions selector on `ChatPage.tsx`, `Phase 2` badge & modal error banners on `ProjectsPage.tsx`, clean error parsing & CSS import ordering
  - [x] Removed public debug/DDL endpoints (`/health/users`, `/health/migrate-phase2`) and updated `/health` to `version: 0.2.0, phase: 2`
  - [x] Added backend unit & API test suite (`memoryos/backend/tests/test_core_and_phase2.py`, 10/10 passing)
  - [x] Frontend TypeScript + Vite build passing (`tsc -b && vite build`)
  - [x] Live end-to-end API verification on Railway + Supabase + Qdrant passing (v1 upload, v2 re-upload + real AI diff, downloads of both versions, hybrid search chat recalling file content, fact extraction, timeline, stats)
  - [x] Added `.pdf` (`pypdf`), `.docx` (`python-docx`), and `.pptx` (`python-pptx`) text/table/notes extraction, `/files/supported-types` endpoint, versioned diff support across document re-uploads, and UI icons/format viewer
  - [x] Persistent in-chat file attachments (with or without accompanying prompt text), automatic saving to Project Files, and direct in-chat file removal & download controls
  - [x] End-to-end latency & responsiveness overhaul: Supavisor-safe `QueuePool` + explicit-transaction `run_readonly` retry recovery, single-query `list_sessions`/`stats`/`list_files`, parallelized `upload_file` & batch Gemini embeddings/Qdrant upserts, parallelized `chat` retrieval + background turn indexing, combined `/memory/{id}/overview`, and frontend React Query caching/prefetching across sections
  - [x] Full UI & responsive redesign: applied bioluminescent jellyfish palette (`#020916` / `#07122b` / `#0e1e48`, `#53457d` → `#2e3e91` → `#0d68b9` blends, `#6cb6ff` & `#d6b8e0` accents, `#f5f7ff` crisp text), plain radial background (no grid overlay or glowing `.pulse` dots), compact two-column viewport-clamped `Profile Settings` modal, adaptive desktop/tablet/mobile layouts + `100dvh` chat shell + slide-over Memory drawer, and single-screen mobile auth screens (`MemoryOS` brand + tagline only)
  - [x] `.gitignore` audit — all secrets protected, real `tests/` suite unignored
  - [x] Documentation synced (`README.md`, `memoryos/frontend/README.md`, `Architecture.md`, `Design.md`, `Phases.md`, `Memory.md`)
  - [x] **Cross-Project Search & Targeted Chat Recall (Dec 2026):**
    - Added `app/memory/project_search.py` and `GET /api/v1/projects/search?q=...` searching authenticated user projects across name, description, `tech_stack`, `memory_facts`, `memory_episodes`, `project_files`, and Qdrant file chunks
    - Added targeted cross-project recall in `api/chat.py` + `llm/prompt_builder.py` (`RULE-7` scoped lookup with stop-word/guardrail preventing broad account memory dumps, skipping foreign-fact cloning into local memory, and persisting `[[MEMORYOS_RECALLED:...]]` jump chips across session reloads) and clickable `Open <project> →` chips in `ChatPage.tsx`
    - Added Search Projects bar with match badges & snippet previews in `ProjectsPage.tsx`
    - Added automated unit/API tests in `tests/test_core_and_phase2.py` (29/29 passing) and verified `npm run build` + `npm run lint`
  - [x] **Phase 3 Core — Self-Healing Memory Engine (Jan 2027):**
    - Added Alembic migration `c4f8a3d2e615` (`memory_conflicts` + `feedback` tables with PostgreSQL RLS lockdown) applied cleanly to live Supabase DB
    - Added `app/memory/self_healing/` (`staleness_detector.py`, `conflict_resolver.py`, `consolidator.py`, `gap_detector.py`, `health_service.py`) + Celery/Beat worker `app/worker.py` (`celery==5.4.0`, `redis==5.2.1`) + Upstash REST cooldown support & non-blocking chat fallback
    - Added `/memory/{id}/health`, `/memory/{id}/self-heal`, `/memory/{id}/conflicts`, `/memory/{id}/conflicts/{cid}/resolve`, and `/memory/{id}/facts/{fid}/restore` endpoints, plus proactive `knowledge_gap_hint` on `chat.py` and updated `/health` (`version: 0.3.0`, `phase: 3`)
    - Built Memory Health Dashboard UI (`HealthPage.tsx` at `/health/:projectId`) and chat sidebar health indicator linking cleanly from `ChatPage`, `FilesPage`, and `TimelinePage`
  - [x] **Phase 3 Feedback & Issue Reporting MVP — Option B Context-Aware (Jan 2027):**
    - Added `app/api/feedback.py` (`POST /api/v1/feedback`, `GET /api/v1/feedback/mine`), optional JWT dependency (`get_optional_current_user_id`), project ownership verification, honeypot + Upstash Redis/memory rate-limit & duplicate guards (`app/services/rate_limit.py`), and Resend REST alerts (`app/services/feedback_email.py` defaulting recipient to `support.memoryos@gmail.com` via `httpx`, preserving saved DB records when `RESEND_API_KEY` is unset or delivery fails)
    - Built single reusable `FeedbackFormContent` + `FeedbackModal` + `/feedback` `FeedbackPage` mounted across `LoginPage` (`Contact / Feedback`), `RegisterPage` bottom-left (`Need help with something? ↗` → `/feedback?source=RegisterPage`), `ProjectsPage` user dropdown (`💬 Feedback / Help` + optional project selector), and workspace headers (`ChatPage`, `FilesPage`, `TimelinePage`, `HealthPage` auto-attaching `source_page`, `project_id`, and `project_name`)
    - Verified `38/38` backend tests passing (including Resend `200 OK` alert delivery & failed-notification retry tests), `npm run build` (`413` modules) + `oxlint` (`0` errors), full Chrome E2E QA, and **live Resend email delivery to `support.memoryos@gmail.com`** (`RESEND_API_KEY`, `FEEDBACK_FROM_EMAIL`, `FEEDBACK_TO_EMAIL` configured locally and on Railway)
    - Organized feedback specs & runbook inside `memoryos/docs/` (`Feedback_system.md`, `Feedback_Email_and_Supabase_Setup.md`) and pushed 5 sequential Phase 3 commits (`1cf48c0`..`d0bbbf9`) to `origin/main`

## 🔨 Currently Being Worked On

- Phases 1, 2, and 3 (including Cross-Project Search & Recall, Self-Healing Memory Engine & Health Dashboard, and Context-Aware Feedback with live Resend alerts to `support.memoryos@gmail.com`) are complete, verified, and pushed to GitHub (`main`) for live Railway + Vercel deployment. Ready to begin **Phase 4 (Enterprise Scale)** or optional **Phase 2.5 (VS Code extension / CLI)**.

## ⏭️ Next Up

1. **Optional Deferred Phase 2.5 Interfaces:**
   - VS Code extension (`vscode-extension/`) for editor file capture & memory recall
   - CLI (`cli/` — `memoryos ask`, `push`, `status`)
2. **Next Core Milestone — Phase 4: Enterprise Scale (Weeks 19–26):**
   - Org multi-tenancy + PostgreSQL RLS + RBAC (`owner`, `admin`, `member`, `viewer`)
   - Knowledge Graph (Tier 4)
   - Public REST API & Python/JS/Go SDKs + Helm chart
   - Admin Feedback Dashboard + RBAC/security testing + controlled external beta validation
3. **Phase 5 — Ecosystem (Weeks 27–36):**
   - GitHub/Jira/Notion integrations (including feedback-to-ticket sync), JetBrains/Neovim plugins, shared team memory, feedback screenshots/analytics/AI triage, SaaS billing

## 🧭 Decisions Log (append-only — don't edit past entries, add new ones)

| Date | Decision |
|---|---|
| 2026-07-28 | Fine-tune/extend existing models + build product layer, not train from scratch |
| 2026-07-28 | Keep original free-tier stack; do not port to Azure despite having $100 Azure credit |
| 2026-07-28 | Use Antigravity as the primary build/dev environment |
| 2026-07-28 | Build strictly phase-by-phase; do not build ahead (see `Rules.md` §2, §4) |
| 2026-07-28 | Phase 1 backend uses Gemini 2.0 Flash as default LLM model |
| 2026-07-28 | Tailwind CSS v4 used (latest, with @tailwindcss/vite plugin) |
| 2026-07-28 | All API routes mounted under /api/v1 prefix for future versioning |
| 2026-08-04 | Switched LLM model from gemini-2.0-flash (quota exhausted, limit:0) to gemini-3-flash-preview |
| 2026-08-04 | Switched embedding model from text-embedding-004 (discontinued) to gemini-embedding-001 (3072-dim) |
| 2026-08-04 | Restructured chat.py to use short-lived DB sessions — Supabase drops idle connections during long Gemini API calls |
| 2026-08-04 | Added ResourceExhausted fast-fail in Gemini client to prevent 30s+ SDK retry hangs |
| 2026-08-05 | Reduced SQLAlchemy pool_recycle from 3600s to 300s for Supabase free-tier compatibility |
| 2026-08-11 | Rewrote all frontend pages with inline styles to fix Tailwind class spacing conflicts |
| 2026-08-13 | Initialized git repo; created Railway (railway.toml) + Vercel (vercel.json) deployment configs |
| 2026-08-25 | Deployed to Railway + Vercel. Fixed CORS with hardcoded origins + regex fallback |
| 2026-08-26 | Switched Supabase connection from direct URL to connection pooler (DNS resolution fix on Railway) |
| 2026-08-26 | Added /health/debug endpoint for production diagnostics |
| 2026-09-03 | Full visual overhaul: animated backgrounds, glassmorphism, premium split-screen auth, card hover effects |
| 2026-09-03 | Added user management: update profile, change password, delete account (backend + frontend) |
| 2026-09-03 | Added project rename/delete UI with confirmation modals |
| 2026-09-03 | Added ReactMarkdown + remark-math + rehype-katex for formatted AI responses |
| 2026-09-03 | Chat retry logic: 2 retries with exponential backoff, 60s frontend + backend timeout |
| 2026-09-03 | Updated system prompt for concise responses: 200-400 word max, no LaTeX $..$ syntax |
| 2026-09-09 | Added animated thinking indicator with 8 cycling status phrases while AI generates |
| 2026-10-30 | Phase 2: Files limited to 10MB max, text/code files only (images/PDFs deferred) |
| 2026-10-30 | Phase 2: VS Code extension and CLI deferred to end of Phase 2 / Phase 2.5 |
| 2026-10-30 | Phase 2: rank-bm25 chosen for BM25 keyword search (pure Python, $0/month, no Elasticsearch) |
| 2026-10-30 | Phase 2: RRF fusion with k=60 merges semantic + BM25 ranked lists (standard from RRF paper) |
| 2026-10-30 | Phase 2: BM25 indexes built in-memory at query time (project memory is small enough; caching added later if needed) |
| 2026-10-30 | Phase 2: Fact extraction runs non-blocking after response is sent (same pattern as embedding storage) |
| 2026-10-30 | Phase 2: Short-lived DB sessions strictly enforced around each operation to avoid Supabase connection drops during slow Gemini calls |
| 2026-11-19 | Excluded `/auth/login` and `/auth/register` from global Axios 401 redirect interceptor; added client-side validation & specific login error messages |
| 2026-11-27 | Changed SQLAlchemy relationship loading on User/Project from `lazy="selectin"` to `lazy="select"` so auth queries stay isolated from unmigrated child tables |
| 2026-12-07 | Applied Alembic migration `b3e7f2a1c504` to production Supabase; disabled asyncpg statement cache in `alembic/env.py` for PgBouncer compatibility |
| 2026-12-07 | Fixed Qdrant file point IDs (`uuid5`), `chunk_text` overlap guard, Supabase Storage versioned uploads (`{project_id}/v{n}/{filename}`) + real AI diff summaries, and removed public `/health/users` & `/health/migrate-phase2` endpoints |
| 2026-12-07 | Switched primary LLM to `gemini-3.5-flash-lite` with `gemini-flash-lite-latest` fast/fallback chain after hitting `gemini-3-flash-preview` 20 RPD free-tier quota |
| 2026-12-07 | Added backend `unittest` suite (`tests/test_core_and_phase2.py`), backend email DNS/password validation, and UI Version History/Download + Session sidebar controls |
| 2026-12-07 | Added `.pdf` (`pypdf`) and `.docx` (`python-docx`) parsing, table extraction, v1→v2 diff extraction, and `GET /files/supported-types` endpoint (still \$0/month OSS stack) |
| 2026-12-07 | Switched external Supabase pooler connections to SQLAlchemy `NullPool`, refactored `files.py` uploads to short-lived DB sessions, and wrapped sync Qdrant SDK calls in `asyncio.to_thread` to prevent PgBouncer socket drops & loop blocking |
| 2026-12-08 | Replaced per-request `NullPool` handshakes with bounded `QueuePool` (45s recycle) + `AUTOCOMMIT` read-only pool (`run_readonly` with automatic stale-socket retry), batched Gemini embeddings & Qdrant upserts (`_known_collections` cache), eliminated `list_sessions` N+1 queries, parallelized `upload_file`/`chat` I/O, added `/memory/{id}/overview`, and enabled React Query caching/prefetching across project sections |
| 2026-12-08 | Kept read pool in explicit transaction mode (`BEGIN`/`ROLLBACK`, no `AUTOCOMMIT`) so Supavisor port 6543 pins Postgres backends between `asyncpg` prepare & execute steps, and consolidated `timeline`/`overview`/`chat` DB reads onto single pooled sessions |
| 2026-12-08 | Added `.pptx` slide/table/notes extraction via `python-pptx`, plus persistent chat file attachment cards (with or without prompt text) stored inline in episode records and synchronized with Project Files for direct in-chat download & removal |
| 2026-12-08 | Redesigned frontend theme using the jellyfish artwork palette (`#020916` abyssal base, `#07122b`/`#0e1e48` surfaces, `#53457d`–`#2e3e91`–`#0d68b9` blends, `#d6b8e0` lilac & `#6cb6ff` sky-azure accents, `#f5f7ff` crisp text), plain radial background, rethemed `favicon.svg` + `index.html`, and zero glowing dots |
| 2026-12-08 | Fixed modal viewport overflow (`max-height: calc(100dvh - 32px)`, `overflow-y: auto`) in `index.css` and refactored `Profile Settings` in `ProjectsPage.tsx` into a compact responsive 2-column layout so all settings fit cleanly within normal screens without clipping |
| 2026-12-08 | Made entire website responsive across desktop, tablet (`<= 960px`), and smartphone (`<= 640px` / `<= 440px`): adaptive auth split-to-stack layouts, wrapping headers & file rows, `minmax(min(100%, 280px), 1fr)` projects grid, `100dvh` mobile chat shell, and a slide-over Memory Stats/Sessions/Facts drawer on tablet & mobile |
| 2026-12-08 | Simplified auth hero on `LoginPage.tsx` and `RegisterPage.tsx` to display only the dominant `MemoryOS` title (`56px`/`36px`) above the smaller tagline (`24px`/`16px`), removing the description paragraph and feature list so the login/register pages fit in a single phone screen without scrolling |
| 2026-12-08 | Synced `README.md`, `memoryos/frontend/README.md`, `Architecture.md`, `Design.md`, `Phases.md`, and `Memory.md` to reflect actual Phase 1–2 implementation, UI/responsive changes, and next-step Phase 3 / Phase 2.5 roadmap |
| 2027-01-01 | Implemented Phase 3 together (Self-Healing Memory engine + Celery worker + `HealthPage.tsx` AND Feedback MVP + `FeedbackModal` + `FeedbackPage` at `/feedback`), moved `ProjectsPage` entry into the user profile dropdown menu (`💬 Feedback / Help`), added bottom-left `"Need help with something? ↗"` redirect on `RegisterPage`, defaulted alert email to `support.memoryos@gmail.com` with safe DB preservation when `RESEND_API_KEY` is absent, and applied Alembic migration `c4f8a3d2e615` to Supabase |
| 2027-01-02 | Verified live Resend email delivery to `support.memoryos@gmail.com` using `onboarding@resend.dev` on a Resend account registered to `support.memoryos@gmail.com`, organized `Feedback_system.md` & setup runbook inside `memoryos/docs/`, updated project docs (`README.md`, `Memory.md`, `Phases.md`, `Design.md`, `01_project_foundation.md`), and pushed Phase 3 sequentially to GitHub (`main`) |

## 📝 How to Update This File

After finishing a task:
1. Move the item from "Currently Being Worked On" or "Next Up" into "✅ Completed"
2. Update "Currently Being Worked On" with whatever comes next
3. Add any new decisions to the Decisions Log with today's date
4. Update the "Last updated" date at the top
5. If a task revealed a schema or architecture change, update
   `Architecture.md` in the same pass — don't let the docs drift from the code
