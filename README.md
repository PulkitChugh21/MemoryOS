# 🧠 MemoryOS

> A universal, enterprise-grade, persistent AI workspace that remembers project history, decisions, and shared files — so users never have to repeatedly explain their context to an AI assistant.

MemoryOS gives AI assistants **persistent long-term memory** instead of treating every conversation as an isolated session.

It combines **episodic, semantic, and structured memory** with hybrid retrieval (`Qdrant` + `BM25` + `RRF`), **cross-project search & targeted recall**, a **Phase 3 Self-Healing Memory Engine** (staleness TTLs, conflict resolution, old-episode consolidation, knowledge gap detection, and Memory Health Dashboard), and a **context-aware Feedback & Issue Reporting system** delivering email alerts to `support.memoryos@gmail.com`.

🌐 **Live Web App:** [https://memory-os-gamma.vercel.app](https://memory-os-gamma.vercel.app)  
⚙️ **Live API:** [https://memoryos-production-cf09.up.railway.app](https://memoryos-production-cf09.up.railway.app)

---

## 🎯 Why MemoryOS?

Today's AI assistants are powerful, but their memory is limited to individual conversations or manually pasted context.

When working on a long-running project, users repeatedly have to re-explain:

- What happened previously
- Which architectural or product decisions were made and why
- What the current project state and tech stack are
- Files, documents, code, or specifications shared in earlier sessions

MemoryOS eliminates that repetition tax by creating a **persistent, project-isolated memory layer** between users and Gemini.

---

## ✨ What Has Been Built So Far

### Phase 1 — Foundation ✅ Complete & Live
- 🧠 **Episodic Memory** — Full chronological storage of every conversation turn per project and session
- 🔍 **Semantic Search** — `gemini-embedding-001` (`3072-dim`) vector indexing & retrieval in Qdrant Cloud
- 🔗 **Cross-Session Recall** — Recent Sessions sidebar selector + cross-session memory retrieval
- 💬 **Context-Aware Chat** — `gemini-3.5-flash-lite` primary LLM with `gemini-flash-lite-latest` fallback, concise structured prompts, and retry/backoff
- 📊 **Memory Stats Dashboard** — Live episode, session, vector, structured fact, and file counts
- 📝 **Rich Markdown & Math** — GitHub-flavored Markdown, syntax code blocks, and KaTeX math notation
- 👤 **Auth & Account Management** — Registration (with email DNS/MX & password complexity validation), JWT login, profile editing, password change, and account deletion
- ✏️ **Project Management & Isolation** — Create, rename, and delete projects with strict per-user namespace isolation

### Phase 2 — Multi-Modal Ingestion, Performance & UX Polish ✅ Complete & Live
- 📄 **Multi-Format Document Ingestion** — Upload text, code, config/logs, **PDF (`.pdf`)**, **Word (`.docx`)**, and **PowerPoint (`.pptx`)** files up to 10 MB via `pypdf`, `python-docx`, and `python-pptx` (with `/files/supported-types` endpoint and expandable UI format guide)
- 🔄 **File Versioning & AI Diff Summaries** — Re-uploading a matching filename stores versioned objects (`{project_id}/v{version}/{filename}`) in Supabase Storage, updates Qdrant chunk vectors (`uuid5`), and generates real Gemini diff summaries with a **Version History** modal & per-version download
- 📎 **Persistent Chat File Attachments** — Attach and send one or multiple files inline in chat (with or without accompanying prompt text); uploaded files persist inside chat messages, sync automatically to Project Files, and support direct in-chat **Download** and **Remove**
- 🧠 **Structured Facts (Tier 3)** — Background Gemini fact extraction (`decision`, `preference`, `entity`, `tech_stack`, `goal`, `milestone`, `open_question`) surfaced in the prompt and right-hand Facts panel
- ⚡ **Hybrid Search (Semantic + BM25 + RRF)** — Combines Qdrant semantic results with in-memory `rank-bm25` keyword scores using Reciprocal Rank Fusion (`k=60`) and recency/source-type re-ranking
- 📅 **Memory Timeline** — Chronological event viewer across conversations, file uploads/updates, and extracted facts with filter chips and expandable details
- 🚀 **Low-Latency Pooling & Caching** — Bounded Supavisor-safe SQLAlchemy `QueuePool` (explicit transaction read/write pools with stale-socket retry), batched Gemini embeddings & Qdrant upserts (`_known_collections` cache), parallelized chat retrieval + background indexing, combined `GET /memory/{id}/overview`, and frontend TanStack React Query caching/prefetching
- 🎨 **Bioluminescent Midnight UI & Responsive Layout** — Jellyfish-inspired deep abyssal palette (`#020916`, `#07122b`, `#53457d` → `#2e3e91` → `#0d68b9` blends, `#6cb6ff` & `#d6b8e0` accents, `#f5f7ff` crisp text), plain radial background, clean dot-free UI, single-screen mobile auth screens, two-column viewport-clamped **Profile Settings** modal, `100dvh` chat shell, and a slide-over **🧠 Memory** drawer across desktop, tablet, and smartphone viewports
- 🔍 **Cross-Project Search & Targeted Chat Recall** — Search across all user projects (`GET /api/v1/projects/search`) by keyword, tech stack, facts, files, or conversations, and recall details from matching projects directly in chat with `RULE-7` anti-dump & no-cloning safeguards and `Open <project> →` navigation links
- 🧪 **Automated Verification** — Backend test suite (`tests/test_core_and_phase2.py`, 38/38 passing) and TypeScript + Vite production builds (`tsc -b && vite build`)

### Phase 3 — Self-Healing Memory & Feedback MVP ✅ Complete & Pushed
- ⚖️ **Conflict Detection & Resolution (`conflict_resolver.py`)** — Deterministic + Gemini fast-judge conflict detection (`memory_conflicts`) with Keep Fact A / Keep Fact B / Update / Dismiss actions
- ⏳ **Domain-Aware Staleness Sweeps (`staleness_detector.py`)** — Marks expired facts stale by domain TTL (`tech_stack`/`file_fact`: 7d, `open_question`: 14d, `decision`: 30d, `preference`/`entity`/`goal`: 90d, `milestone`: 180d) with one-click fact restoration
- 🗜️ **Episode Consolidation (`consolidator.py`)** — Compresses old conversation turns (`>30 days`) into concise summaries (`is_compressed = true`) with offline fallback
- 🔍 **Knowledge Gap Detection (`gap_detector.py`)** — Surfaces missing project context on `/health/:projectId` and non-intrusive `knowledge_gap_hint` guidance on sparse chat queries
- 🩹 **Memory Health Dashboard (`/health/:projectId`)** — Displays Overall Health, Coverage Score, Freshness %, unresolved conflicts, gaps, stale facts, and on-demand self-healing scans (`POST /api/v1/memory/{id}/self-heal`)
- ⚙️ **Celery + Upstash Redis Worker (`app/worker.py`)** — Periodic self-healing sweeps, Upstash REST scan cooldowns, and automated retry task for failed feedback alerts
- 💬 **Context-Aware Feedback & Resend Alerts (`/feedback`, `FeedbackModal`)** — Single reusable form across `LoginPage` (`Contact / Feedback`), `RegisterPage` bottom-left (`Need help with something? ↗` → `/feedback`), `ProjectsPage` user dropdown (`💬 Feedback / Help` + optional project selector), and workspace headers (`ChatPage`, `FilesPage`, `TimelinePage`, `HealthPage` auto-attaching `source_page` + active project), backed by `feedback` (RLS enabled), honeypot + Upstash rate-limit/dedup guards, and Resend HTML emails to `support.memoryos@gmail.com`

---

## 🧠 Memory Architecture

### 🕒 Episodic Memory (Tier 1) ✅
Stores conversations, attachments, and session history chronologically in PostgreSQL — **what happened and when**.

### 🔍 Semantic Memory (Tier 2) ✅
Vector embeddings (`3072-dim`) of conversation turns and parsed document/code chunks in Qdrant — **meaning-based retrieval across phrasing differences**.

### 📊 Structured Memory (Tier 3) ✅
Explicit key-value project facts extracted automatically by Gemini — **decisions, tech stack, goals, preferences, open questions, and milestones**.

### 🩹 Self-Healing Memory (Tier 3.5 / Health Layer) ✅
Automated and on-demand workflows (`worker.py` + `self_healing/`) that detect contradicting facts (`memory_conflicts`), flag TTL-stale facts, compress older episodes (`>30d`), and surface coverage/health metrics and knowledge gaps.

---

## 🔄 How It Works

```text
User Message / Attached File(s)
    │
    ├──► Parse & Chunk (.pdf, .docx, .pptx, code, text) ──► Supabase Storage + ProjectFile DB
    │
    ▼
Parallel Context Retrieval
    ├── Structured Facts (PostgreSQL pooled read)
    ├── Episodic Recent Turns + Conversation History
    ├── Semantic Search (Gemini Embedding 001 → Qdrant 3072-dim)
    └── BM25 Keyword Search (rank-bm25) → RRF Fusion (k=60) + Re-ranking
           │
           ▼
    Prompt Builder (Facts + Ranked Context + History + Budget Guard)
           │
           ▼
    Gemini 3.5 Flash-Lite → Context-Aware Response
           │
           ▼
    Background Post-Turn & Self-Healing Pipeline
        ├── Persist episodes, batch-embed vectors, extract structured facts
        └── Cooldown-gated Self-Healing sweep (conflicts, TTL staleness, >30d compression)
```

---

## 🏗️ Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 19, TypeScript, Vite 8, Tailwind CSS v4, TanStack Query, Zustand, ReactMarkdown, KaTeX, Axios |
| **Backend** | Python 3.12+, FastAPI, Async SQLAlchemy (`QueuePool`), Alembic, Celery + Redis (`upstash-redis`), `rank-bm25`, `pypdf`, `python-docx`, `python-pptx`, `tiktoken` |
| **Database & Storage** | Supabase PostgreSQL (Supavisor pooler + RLS) + Supabase Storage (versioned files) |
| **Email Alerts** | Resend REST API (via `httpx`) → `support.memoryos@gmail.com` |
| **Vectors** | Qdrant Cloud (`3072-dim` cosine collections per project) |
| **AI Models** | `gemini-3.5-flash-lite` (with `gemini-flash-lite-latest` fallback) & `gemini-embedding-001` |
| **Auth** | PyJWT / `python-jose` + `bcrypt` |
| **Deploy** | Railway (FastAPI backend), Vercel (React frontend) |

---

## 📂 Project Structure

```text
memoryos/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── auth.py            # Registration, login, profile update, password, delete
│   │   │   ├── chat.py            # Hybrid-retrieval chat, cross-project recall, knowledge gap hints
│   │   │   ├── feedback.py        # Public & authenticated feedback submission + user history
│   │   │   ├── files.py           # Multi-format upload, version history, AI diffs, download, delete
│   │   │   ├── health.py          # /health + readiness checks (version 0.3.0, phase 3)
│   │   │   ├── memory.py          # /overview, /health, /self-heal, /conflicts, facts, timeline, stats
│   │   │   └── projects.py        # Project CRUD + GET /projects/search
│   │   ├── core/                  # config.py, security.py, logging.py
│   │   ├── db/                    # models.py, session.py (write pool + readonly pool)
│   │   ├── llm/                   # gemini_client.py, embeddings.py, fact_extractor.py, prompt_builder.py
│   │   ├── memory/
│   │   │   ├── episodic.py        # Tier 1: episodes & sessions
│   │   │   ├── semantic.py        # Tier 2: Qdrant batch upsert & semantic search
│   │   │   ├── structured.py      # Tier 3: structured facts CRUD
│   │   │   ├── bm25_search.py     # Pure-Python BM25 keyword search
│   │   │   ├── retrieval.py       # Hybrid semantic + BM25 RRF fusion
│   │   │   ├── project_search.py  # User-scoped cross-project search & targeted recall
│   │   │   ├── file_processor.py  # Parsing (.pdf/.docx/.pptx/code/text), chunking, diffs, storage
│   │   │   └── self_healing/      # Phase 3: conflict_resolver, staleness_detector, consolidator, gap_detector, health_service
│   │   ├── services/              # Resend feedback_email.py + Upstash Redis/fallback rate_limit.py
│   │   ├── worker.py              # Celery worker & beat schedule (sweeps + email retry)
│   │   └── schemas/               # Pydantic request/response contracts
│   ├── alembic/                   # Database migrations (c4f8a3d2e615 live on Supabase)
│   ├── tests/                     # test_core_and_phase2.py (38 unit & API tests)
│   └── requirements.txt
├── docs/
│   ├── Feedback_system.md         # Detailed feedback & issue-reporting specification
│   └── Feedback_Email_and_Supabase_Setup.md # Supabase RLS & Resend alert runbook
└── frontend/
    ├── public/favicon.svg
    └── src/
        ├── api/client.ts          # Axios client, interceptors, API modules
        ├── components/            # Reusable FeedbackFormContent.tsx & FeedbackModal.tsx
        ├── lib/
        │   ├── fileUtils.ts       # Shared file icons, size & date formatting helpers
        │   └── queryClient.ts     # TanStack React Query configuration
        ├── pages/                 # LoginPage, RegisterPage, FeedbackPage, ProjectsPage, ChatPage, FilesPage, TimelinePage, HealthPage
        └── store/                 # authStore.ts, chatStore.ts
```

---

## 🔜 What's Next (Roadmap)

### Optional Phase 2.5 — Developer Interfaces
- VS Code extension (`vscode-extension/`) for capturing workspace edits and recalling project memory inside the editor
- CLI (`cli/`) for terminal workflows (`memoryos ask`, `memoryos push`, `memoryos status`)

### Next Core Build — **Phase 4: Enterprise Scale**
- **Organization Multi-Tenancy & RBAC:** Hard org namespace isolation, PostgreSQL Row Level Security (`rls.sql`), and `owner` / `admin` / `member` / `viewer` permissions
- **Tier 4 Knowledge Graph:** Entity-relationship graph traversal (`+2` hops) layered onto hybrid retrieval
- **Public REST API & SDKs:** Versioned, rate-limited public API with Python, JavaScript, and Go SDKs + self-hosted Kubernetes Helm chart
- **Admin Feedback Dashboard & Beta Validation:** RBAC-protected feedback search/filtering/triage (`New` / `In Progress` / `Resolved`), security testing, and external beta validation

### Later — **Phase 5: Ecosystem**
- GitHub, Jira/Linear, and Notion integrations (including syncing triaged feedback into tickets), JetBrains & Neovim plugins, shared team collaboration, SaaS billing (Stripe), and advanced feedback analytics/attachments/AI clustering.

---

## ⚙️ Getting Started

### Prerequisites

- Python 3.12+
- Node.js 20+ & npm
- Google Gemini API key
- Supabase project (PostgreSQL + Storage)
- Qdrant Cloud cluster

### Local Development

**Backend:**
```bash
cd memoryos/backend
python -m venv venv
.\venv\Scripts\activate      # Windows (or: source venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
alembic upgrade head
python -m app.main
```

**Frontend:**
```bash
cd memoryos/frontend
npm install
npm run dev
```

Create `.env` in `memoryos/backend` (see `.env.example`) and `.env.local` in `memoryos/frontend` (`VITE_API_URL=http://localhost:8000`).

> **⚠️ Never commit `.env` or expose API keys, database passwords, service keys, or JWT secrets.**

---

## 📚 Documentation

| Document | Description |
|---|---|
| [PRD.md](PRD.md) | Product requirements, problems solved, target users, and success criteria |
| [Architecture.md](Architecture.md) | System layers, memory pipelines, DB schema, folder structure, and env vars |
| [Design.md](Design.md) | Bioluminescent Midnight Ocean palette, typography, and responsive UI tokens |
| [Memory.md](Memory.md) | Living project log — completed work, current status, next steps, and decisions |
| [Phases.md](Phases.md) | Detailed 5-phase build roadmap and scope boundaries |
| [Rules.md](Rules.md) | Approved stack constraints, security boundaries, and coding conventions |
| [memoryos/docs/Feedback_system.md](memoryos/docs/Feedback_system.md) | Feedback & Issue Reporting architecture and UX specification |
| [memoryos/docs/Feedback_Email_and_Supabase_Setup.md](memoryos/docs/Feedback_Email_and_Supabase_Setup.md) | Supabase RLS migration and Resend live email setup guide |
| [memoryos/frontend/README.md](memoryos/frontend/README.md) | Frontend architecture, routes, theme system, and scripts |
