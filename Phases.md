# MemoryOS — Build Phases

*Companion to `PRD.md` (what/why), `Architecture.md` (how), and `Rules.md`
(boundaries). Build phases strictly in order — do not start a phase until
the previous one is deployed and stable. See `Rules.md` §4 on not building
ahead of the current phase.*

---

## Phase 1 — Foundation (Weeks 1–6) ✅ COMPLETE

**Goal:** A live, deployed, working AI assistant with basic memory and multi-user auth.

- ✅ FastAPI backend with full async SQLAlchemy + Supabase PostgreSQL
- ✅ JWT Auth — registration, login, email/password validation, profile management, account delete
- ✅ Episodic memory: store and retrieve conversation history per project and session
- ✅ Gemini API integration (`gemini-3.5-flash-lite` + `gemini-flash-lite-latest` fallback) & `gemini-embedding-001` (`3072-dim`)
- ✅ Qdrant vector store — embed and search conversation chunks per project namespace
- ✅ React web app — auth flow, project management, chat interface with markdown + KaTeX rendering
- ✅ Railway + Vercel deployment — live public URLs

**Shipped:** `users`, `projects`, `memory_episodes` tables · auth + project +
chat + memory endpoints · Master System Prompt with RULE-1, 2, 4, 5, 7, 8 active.

---

## Phase 2 — Multi-Modal Ingestion, Performance & Responsive UI (Weeks 7–12) ✅ COMPLETE

**Goal:** Users can share files, documents, code, and structured project knowledge — fast, versioned, and accessible across all devices.

- ✅ Multi-format document & file upload (`pypdf` for `.pdf`, `python-docx` for `.docx`, `python-pptx` for `.pptx`, code, web, config/logs up to 10 MB) + Supabase Storage versioning (`{project_id}/v{version}/{filename}`) + real Gemini AI diff summaries
- ✅ Structured memory store (`memory_facts`) — automatic Gemini fact extraction from conversations
- ✅ Hybrid search — BM25 keyword (`rank-bm25`) + semantic (`Qdrant`) combined via RRF fusion (`k=60`) and recency/source-type re-ranking
- ✅ Persistent in-chat file attachments (send with or without text, stored in episode history & Project Files, downloadable/removable directly from chat)
- ✅ Performance overhaul — bounded Supavisor-safe SQLAlchemy `QueuePool` (write + readonly pools), batch Gemini embeddings & Qdrant upserts, combined `/memory/{id}/overview`, and frontend TanStack React Query caching/prefetching
- ✅ Memory Timeline UI (`/timeline/:projectId`) with event category filters and expandable detail cards
- ✅ File Management UI (`/files/:projectId`) with drag-and-drop upload, supported-formats drawer, Version History modal, and delete
- ✅ Responsive Bioluminescent Midnight UI across desktop, tablet, and smartphone (`100dvh` chat, slide-over Memory drawer, viewport-clamped two-column Profile Settings modal, single-screen mobile auth screens)
- 🔜 **Deferred to Phase 2.5 (Optional Developer Interfaces):** VS Code extension skeleton (`vscode-extension/`) and CLI tool (`cli/` — `memoryos ask` / `push` / `status`)

**Shipped:** `memory_facts` + `project_files` tables (`b3e7f2a1c504` live migration) · `/files/*` + `/memory/*` endpoints · hybrid retrieval · multi-format ingestion & version diffs.

---

## Phase 3 — Self-Healing Memory & Feedback MVP (Weeks 13–18) ✅ COMPLETE

**Goal:** Memory stays accurate automatically — no manual cleanup needed — while capturing real user feedback and bug reports directly from the app.

### Core Self-Healing Memory
- ✅ Celery worker infrastructure (`app/worker.py` + `celery==5.4.0` + `redis==5.2.1` + Upstash Redis REST cooldown)
- ✅ Conflict resolver (`conflict_resolver.py`) — `memory_conflicts` table + deterministic/LLM judge detects and resolves contradicting `memory_facts` (`keep_a`, `keep_b`, `update`, `dismiss`)
- ✅ Staleness TTL scoring (`staleness_detector.py`) — domain-aware decay sweeps (code 7d, open questions 14d, decisions 30d, goals/preferences 90d, milestones 180d) + fact restore endpoint
- ✅ Memory consolidator (`consolidator.py`) — compresses old conversation episodes (`> 30 days`) into summaries (`is_compressed = true`) with offline fallback
- ✅ Knowledge gap detector (`gap_detector.py`) — proactive gaps + low-confidence `knowledge_gap_hint` on chat responses
- ✅ Memory Health Dashboard UI (`HealthPage.tsx` at `/health/:projectId`) — health score, coverage score, freshness percentage, unresolved conflict resolution cards, stale fact restoration, and on-demand self-healing scan

### Feedback & Issue Reporting System (MVP — Option B Context-Aware Capture)
- ✅ `feedback` PostgreSQL table via Alembic migration `c4f8a3d2e615` (`ON DELETE SET NULL` on nullable `user_id`/`project_id`, `project_name` snapshot, `status`, `notification_status`) + Supabase RLS enabled blocking unauthorized PostgREST access
- ✅ `POST /api/v1/feedback` + `GET /api/v1/feedback/mine` (`app/api/feedback.py`) — Pydantic validation, optional JWT auth (`get_optional_current_user_id`), strict backend project-ownership verification, honeypot + Upstash Redis / fallback IP rate limiting + dedup guard, and Resend email alerts to `support.memoryos@gmail.com` via `httpx` preserving DB records on failure
- ✅ Single reusable context-aware frontend components (`FeedbackFormContent`, `FeedbackModal`, `FeedbackPage` at `/feedback`) across every entry point:
  - **LoginPage:** `Contact / Feedback` link in auth footer (`source_page = LoginPage`, unauthenticated allowed, no project context)
  - **RegisterPage:** bottom-left `"Need help with something? ↗"` link redirecting to `/feedback?source=RegisterPage`
  - **ProjectsPage:** `💬 Feedback / Help` option inside user dropdown menu (`source_page = ProjectsPage`, optional project selector)
  - **Project Workspace (`ChatPage`, `FilesPage`, `TimelinePage`, `HealthPage`):** compact header `Feedback` button (`source_page` & active `project_id`/`project_name` auto-attached, no project selector rendered)
- ✅ Automated verification (`38/38` backend tests passing, Vite build + `oxlint` passing, Chrome E2E QA verified, and live Resend email delivery to `support.memoryos@gmail.com` verified)

**Shipped:** `memory_conflicts` + `feedback` tables (`c4f8a3d2e615` live on Supabase) · `/memory/{id}/health`, `/self-heal`, `/conflicts/*`, `/facts/*/restore`, `/feedback*` endpoints · `HealthPage` + context-aware `FeedbackModal` / `FeedbackPage` + Resend alerts · RULE-3 active end-to-end.

---

## Phase 4 — Enterprise Scale (Weeks 19–26) 🔜 NEXT UP

**Goal:** Production-ready multi-org platform with full RBAC and public API.

- Multi-tenancy — hard namespace isolation per org, Row Level Security (`rls.sql`)
- RBAC — owner, admin, member, viewer roles at org + project level
- Knowledge graph (Tier 4: Neo4j or PostgreSQL graph extension) — entity relationships (`+2` hops traversal)
- Public REST API — versioned, documented, rate-limited
- Python, JavaScript, and Go SDKs
- Self-hosted Helm chart — full Kubernetes deployment package
- **Admin Feedback Dashboard & Beta Validation:** admin-only RBAC-guarded feedback review dashboard + backend endpoints (search by feedback ID/subject/email, filter by type/date/source page/project/status, full detail view, status transitions `New` / `In Progress` / `Resolved`), RLS admin policies, security/authorization testing, and controlled external beta testing prior to Phase 5

**Sub-sequencing note:** Build multi-tenancy + RBAC first (touches existing tables and powers admin feedback authorization), knowledge graph second (additive to hybrid search), and public API + SDKs last.

---

## Phase 5 — Ecosystem (Weeks 27–36)

**Goal:** Integration hub — MemoryOS connects to every tool teams already use.

- GitHub integration — auto-ingest commits, PRs, issues
- Jira / Linear integration — link tickets to memory
- Notion integration — sync docs into semantic memory
- JetBrains + Neovim plugins
- Shared team memory + real-time collaboration
- SaaS billing (Stripe) + usage analytics dashboard
- **Feedback Ecosystem Enhancements *(Future Enhancement)*:** optional bug screenshot attachments (via Supabase Storage), admin internal notes, recurring-issue analytics & AI-assisted categorization/summarization, user-facing feedback reference tracking, notification retry management UI, and auto-creating GitHub Issues / Jira / Linear tickets from triaged feedback

**Sequencing note:** Prioritize by validated user demand across Phases 1–4; sequence Stripe billing early when monetizing and real-time collaboration last.

---

## How to Use This File With Antigravity

- Start a focused session per phase or milestone, feeding `PRD.md` → `Architecture.md` → `Rules.md` → the active phase section above.
- Build strictly what belongs to the active phase without jumping ahead to Phase 4–5 systems.
- Update `Memory.md` and affected documentation files as work finishes so project memory stays accurate.
