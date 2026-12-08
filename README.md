# 🧠 MemoryOS

> A universal, enterprise-grade, persistent AI workspace that remembers project history, decisions, and shared files — so users never have to repeatedly explain their context to an AI assistant.

MemoryOS gives AI assistants **persistent long-term memory** instead of treating every conversation as an isolated session.

It combines **episodic, semantic, and structured memory** with hybrid retrieval (`Qdrant` + `BM25` + `RRF`) and is now ready for **Phase 3 (Self-Healing Memory)** to detect stale facts, resolve contradictions, compress older episodes, and highlight memory health automatically.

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
- 🧪 **Automated Verification** — Backend test suite (`tests/test_core_and_phase2.py`) and TypeScript + Vite production builds (`tsc -b && vite build`)

---

## 🧠 Memory Architecture

### 🕒 Episodic Memory (Tier 1) ✅
Stores conversations, attachments, and session history chronologically in PostgreSQL — **what happened and when**.

### 🔍 Semantic Memory (Tier 2) ✅
Vector embeddings (`3072-dim`) of conversation turns and parsed document/code chunks in Qdrant — **meaning-based retrieval across phrasing differences**.

### 📊 Structured Memory (Tier 3) ✅
Explicit key-value project facts extracted automatically by Gemini — **decisions, tech stack, goals, preferences, open questions, and milestones**.

### 🩹 Self-Healing Memory *(Next: Phase 3 🔜)*
Automated background workers to detect contradicting facts, score domain-aware staleness TTLs, compress older conversation turns into summaries, and surface memory gaps/health metrics.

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
    Background Post-Turn Pipeline (persist turn, batch-embed vectors, extract facts)
```

---

## 🏗️ Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 19, TypeScript, Vite 8, Tailwind CSS v4, TanStack Query, Zustand, ReactMarkdown, KaTeX, Axios |
| **Backend** | Python 3.12+, FastAPI, Async SQLAlchemy (`QueuePool`), Alembic, `rank-bm25`, `pypdf`, `python-docx`, `python-pptx`, `tiktoken` |
| **Database & Storage** | Supabase PostgreSQL (Supavisor pooler) + Supabase Storage (versioned files) |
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
│   │   │   ├── chat.py            # Hybrid-retrieval chat + parallel retrieval + background indexing
│   │   │   ├── files.py           # Multi-format upload, version history, AI diffs, download, delete
│   │   │   ├── health.py          # /health + readiness checks
│   │   │   ├── memory.py          # /overview, episodes, sessions, facts, timeline, stats
│   │   │   └── projects.py        # Project CRUD
│   │   ├── core/                  # config.py, security.py, logging.py
│   │   ├── db/                    # models.py, session.py (write pool + readonly pool)
│   │   ├── llm/                   # gemini_client.py, embeddings.py, fact_extractor.py, prompt_builder.py
│   │   ├── memory/
│   │   │   ├── episodic.py        # Tier 1: episodes & sessions
│   │   │   ├── semantic.py        # Tier 2: Qdrant batch upsert & semantic search
│   │   │   ├── structured.py      # Tier 3: structured facts CRUD
│   │   │   ├── bm25_search.py     # Pure-Python BM25 keyword search
│   │   │   ├── retrieval.py       # Hybrid semantic + BM25 RRF fusion
│   │   │   ├── file_processor.py  # Parsing (.pdf/.docx/.pptx/code/text), chunking, diffs, storage
│   │   │   └── self_healing/      # Phase 3 package placeholder
│   │   └── schemas/               # Pydantic request/response contracts
│   ├── alembic/                   # Database migrations (PgBouncer compatible)
│   ├── tests/                     # test_core_and_phase2.py
│   └── requirements.txt
└── frontend/
    ├── public/favicon.svg
    └── src/
        ├── api/client.ts          # Axios client, interceptors, API modules
        ├── lib/
        │   ├── fileUtils.ts       # Shared file icons, size & date formatting helpers
        │   └── queryClient.ts     # TanStack React Query configuration
        ├── pages/                 # LoginPage, RegisterPage, ProjectsPage, ChatPage, FilesPage, TimelinePage
        └── store/                 # authStore.ts, chatStore.ts
```

---

## 🔜 What's Next (Roadmap)

### Next Part of the Project: **Phase 3 — Self-Healing Memory** *(Plus Optional Phase 2.5 Developer Interfaces)*
1. **Optional Phase 2.5 — Developer Surfaces:**
   - VS Code extension (`vscode-extension/`) for capturing workspace edits and recalling project memory inside the editor
   - CLI (`cli/`) for terminal workflows (`memoryos ask`, `memoryos push`, `memoryos status`)
2. **Phase 3 — Self-Healing Engine (Core Upcoming Build):**
   - **Background Worker Queue:** Celery + Upstash Redis (`app/worker.py`) for idempotent scheduled & post-turn jobs
   - **Conflict Resolver (`conflict_resolver.py`):** `memory_conflicts` table + LLM judge detecting contradictory `memory_facts` with user resolution UI
   - **Staleness Detector (`staleness_detector.py`):** Domain-aware TTL decay sweeps (code 7d, architectural decisions 30d, goals 90d)
   - **Memory Consolidator (`consolidator.py`):** Periodic compression of older raw conversation episodes (>30 days) into dense summaries (`is_compressed = true`)
   - **Knowledge Gap Detector (`gap_detector.py`):** Prompts the user cleanly when retrieval confidence is low
   - **Memory Health Dashboard:** UI displaying coverage score, freshness percentage, unresolved conflicts, and consolidation actions

### Later Phases
- **Phase 4 — Enterprise Scale:** Organization multi-tenancy, Row Level Security (RLS), RBAC roles, Knowledge Graph (Tier 4), public versioned REST API + Python/JS/Go SDKs, and self-hosted Helm/Docker packaging.
- **Phase 5 — Ecosystem:** GitHub, Jira/Linear, and Notion sync, JetBrains/Neovim plugins, shared team memory, and SaaS billing.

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
| [memoryos/frontend/README.md](memoryos/frontend/README.md) | Frontend architecture, routes, theme system, and scripts |
