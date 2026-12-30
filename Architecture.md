# MemoryOS — Architecture

*Companion to `PRD.md` (what/why) and `Rules.md` (constraints). This file
is the how: system layers, implemented pipelines, folder structure, and tech stack.*

## 1. System Architecture Overview

MemoryOS is composed of 8 layers. Data flows from interfaces through ingestion, memory storage, and retrieval before assembling a context-enriched prompt for Gemini, followed by background post-turn persistence and fact extraction.

| Layer | Responsibility | Key Technologies | Status |
|---|---|---|---|
| 1. Interface Layer | Web app (desktop/tablet/mobile), planned IDE & CLI | React 19, Vite 8, VS Code / CLI *(Phase 2.5)* | Web live; VS Code/CLI next |
| 2. API Gateway & Auth | Security, routing, per-user isolation | FastAPI, JWT (`python-jose` + `bcrypt`), CORS | Live |
| 3. Ingestion Pipeline | Parse, chunk, batch-embed, version & diff | `pypdf`, `python-docx`, `python-pptx`, `tiktoken`, Gemini | Live |
| 4. Memory Store | 3-tier persistent memory + versioned file storage | Supabase PostgreSQL (`QueuePool`), Supabase Storage, Qdrant | Live |
| 5. Self-Healing Engine | Conflict resolution, staleness, consolidation, gaps | Celery, Upstash Redis, LLM judge, TTL sweeps | **Next (Phase 3)** |
| 6. Retrieval Layer | Hybrid search, RRF fusion, re-rank, context assembly, scoped project search | Qdrant semantic + `rank-bm25` + RRF (`k=60`) + `project_search.py` | Live |
| 7. LLM Orchestration | Prompt building, fallback chain, fact extraction | `gemini-3.5-flash-lite` + `gemini-flash-lite-latest` | Live |
| 8. Infrastructure | Managed cloud hosting | Railway (backend), Vercel (frontend) | Live |

## 2. Web / App Flows (Implemented)

### 2.1 Chat Request Flow (Core Loop)
```
User sends message and/or attached file(s) from web workspace
        │  (if files attached, upload & index first via /files/upload)
        ▼
API Gateway — verify Bearer JWT, verify user owns project_id
        │
        ▼
Parallel Context Retrieval (`chat.py` + `retrieval.py` + `episodic.py`)
   1. Fetch recent session turns + structured `memory_facts` (pooled readonly session)
   2. Embed query (`gemini-embedding-001`, 3072-dim)
   3. Hybrid search: semantic (`Qdrant`) + keyword (`rank-bm25`)
   4. Fuse via RRF (`k=60`) + re-rank (`rrf_score*0.5 + recency*0.3 + source_boost*0.2`)
   5. Assemble top context chunks + facts within token budget
        │
        ▼
LLM Orchestration — Prompt Builder + Gemini (`gemini-3.5-flash-lite` -> fallback)
        │  returns concise markdown/KaTeX answer + sources_used + session_id
        ▼
Background Post-Turn Tasks (non-blocking after response returns)
   - Store user & assistant turns (`memory_episodes`, including inline `attachments` JSON)
   - Batch-embed turn chunks & upsert into Qdrant (`uuid5` deterministic IDs)
   - Extract structured facts (`llm/fact_extractor.py`) into `memory_facts`
```

### 2.2 File Upload & Chat Attachment Flow
```
User drops/attaches file(s) (FilesPage or ChatPage, up to 10 MB)
        │
        ▼
Parse content (`file_processor.py`):
   - Text / code / web / config -> UTF-8 decode with fallback
   - `.pdf` -> text extraction via `pypdf`
   - `.docx` -> paragraphs & tables via `python-docx`
   - `.pptx` -> slide text, tables & speaker notes via `python-pptx`
        │
        ▼
Parallel Ingestion:
   - Upload binary to Supabase Storage (`{project_id}/v{version}/{filename}`)
   - Chunk text (500 tokens, 100 overlap) & batch-embed (`gemini-embedding-001`)
   - Upsert file chunk points (`uuid5`) to Qdrant
   - If filename already exists in project: increment version + generate Gemini AI diff summary
   - Insert `ProjectFile` row; if uploaded from chat, also store inline attachment ref on `MemoryEpisode`
```

### 2.3 Self-Healing Background Loop *(Planned — Next: Phase 3)*
```
Scheduled & Event-Driven Celery Worker (`app/worker.py` + Upstash Redis):
  - Staleness sweep: flag `memory_facts` past domain TTL (`code` 7d, `decisions` 30d, `goals` 90d)
  - Consolidation sweep: compress `memory_episodes` > 30 days into summaries (`is_compressed = true`)
  - Conflict sweep: LLM judge compares related facts, inserts unresolved rows in `memory_conflicts`
  - Gap detector: surface low-confidence retrieval alerts and targeted follow-up questions
```

## 3. The Memory System Tiers

### Tier 1 — Episodic Memory (`episodic.py`) ✅
Full chronological record of conversations, sessions, and inline `attachments` metadata in Supabase PostgreSQL (`memory_episodes`).

### Tier 2 — Semantic Memory (`semantic.py`) ✅
Vector embeddings in Qdrant Cloud (`project_{project_id}_memories`, `3072-dim` cosine similarity, `gemini-embedding-001`, cached `_known_collections` check).

### Tier 3 — Structured Memory (`structured.py`) ✅
Key-value project facts (`decision`, `preference`, `entity`, `tech_stack`, `goal`, `milestone`, `open_question`) stored in `memory_facts` and injected directly into prompts.

### Tier 4 — Knowledge Graph *(Planned — Phase 4)*
Entity relationships across memory tiers (Neo4j or PostgreSQL graph extension).

## 4. Tech Stack (Current Production)

### Backend
- **FastAPI (`0.115.12`) + Uvicorn** — async REST API + OpenAPI docs
- **SQLAlchemy (`2.0.41` async) + `asyncpg` + Alembic** — split `QueuePool` write engine + explicit-transaction readonly engine (`run_readonly` stale-socket retry), Supavisor/PgBouncer `statement_cache_size=0` compatibility
- **`qdrant-client` (`1.14.2`)** — async-wrapped (`asyncio.to_thread`) vector operations
- **`google-generativeai` (`0.8.5`)** — `gemini-3.5-flash-lite` + `gemini-flash-lite-latest` fallback, `gemini-embedding-001` embeddings
- **Parsers & Search:** `rank-bm25`, `pypdf`, `python-docx`, `python-pptx`, `tiktoken`
- **Auth & Ops:** `python-jose[cryptography]`, `passlib[bcrypt]`, `bcrypt`, `email-validator` (MX/DNS checks), `structlog`, `supabase` Storage client
- **Phase 3 Planned:** `celery` + `upstash-redis` background worker

### Frontend
- **React 19 + TypeScript 6 + Vite 8** — responsive SPA
- **Tailwind CSS v4** (`@tailwindcss/vite`) + responsive breakpoint CSS (`src/index.css`)
- **TanStack Query (`@tanstack/react-query`)** — workspace overview caching & sibling view prefetching
- **Zustand** — auth & chat session state (`authStore.ts`, `chatStore.ts`)
- **React Router v6** — protected routes
- **ReactMarkdown** (`remark-gfm`, `remark-math`, `rehype-katex`) & **Axios**

### Infrastructure
- **Railway** — FastAPI backend (and upcoming Phase 3 Celery worker)
- **Vercel** — React frontend CDN with SPA rewrites
- **Supabase** — PostgreSQL (Supavisor pooler) + Storage buckets
- **Qdrant Cloud** — managed vector collections
- **Upstash Redis** — serverless Redis for Phase 3 Celery / fast caching

## 5. Database Schema

- `users` — id, email, name, hashed_password, preferences, timestamps (`lazy="select"`)
- `projects` — id, owner_id, name, project_type, description, tech_stack, timestamps
- `memory_episodes` — id, project_id, session_id, role, content, summary, attachments (JSON), embedding_id, confidence, created_at
- `memory_facts` — id, project_id, fact_type, key, value, source, confidence, is_stale, ttl_days, timestamps *(implemented Phase 2)*
- `project_files` — id, project_id, filename, size_bytes, mime_type, storage_path, version, diff_summary, chunk_count, uploaded_at *(implemented Phase 2)*
- `memory_conflicts` — conflict_type, fact_a_id, fact_b_id, resolution, status *(planned Phase 3)*

Qdrant collection per project: `project_{project_id}_memories`, **`3072-dim`** vectors (`gemini-embedding-001`), cosine distance.

## 6. Folder & File Structure (Actual + Planned)

```
MemoryOS_Project/
├── PRD.md / Architecture.md / Design.md / Memory.md / Phases.md / Rules.md / README.md
└── memoryos/
    ├── backend/
    │   ├── app/
    │   │   ├── main.py                # FastAPI entrypoint, CORS, global error handler
    │   │   ├── worker.py              # [Phase 3] Celery worker entrypoint
    │   │   ├── api/                   # auth.py, projects.py, chat.py, files.py, memory.py, health.py
    │   │   ├── core/                  # config.py, security.py, logging.py
    │   │   ├── db/                    # models.py, session.py (write + readonly pools)
    │   │   ├── llm/                   # gemini_client.py, prompt_builder.py, embeddings.py, fact_extractor.py
    │   │   ├── memory/
    │   │   │   ├── episodic.py, semantic.py, structured.py, bm25_search.py, retrieval.py, project_search.py, file_processor.py
    │   │   │   └── self_healing/      # [Phase 3] conflict_resolver.py, staleness_detector.py, consolidator.py, gap_detector.py
    │   │   └── schemas/__init__.py
    │   ├── alembic/                   # Migrations (b3e7f2a1c504 live on Supabase)
    │   ├── tests/                     # test_core_and_phase2.py
    │   └── requirements.txt
    ├── frontend/
    │   ├── public/favicon.svg
    │   ├── src/
    │   │   ├── main.tsx, App.tsx, index.css
    │   │   ├── api/client.ts          # Axios client + API wrappers
    │   │   ├── lib/                   # queryClient.ts, fileUtils.ts
    │   │   ├── pages/                 # LoginPage, RegisterPage, ProjectsPage, ChatPage, FilesPage, TimelinePage
    │   │   └── store/                 # authStore.ts, chatStore.ts
    │   ├── README.md, index.html, package.json, vercel.json
    ├── vscode-extension/              # [Phase 2.5] Deferred editor extension
    └── cli/                           # [Phase 2.5] Deferred CLI (`memoryos ask / push / status`)
```

## 7. Environment Variables Reference

| Variable | Where to Get It |
|---|---|
| `GEMINI_API_KEY` | aistudio.google.com → API Keys |
| `DATABASE_URL` | Supabase → Settings → Database → Supavisor Pooler connection string |
| `SUPABASE_URL` | Supabase → Settings → API → Project URL |
| `SUPABASE_SERVICE_KEY` | Supabase → Settings → API → `service_role` key |
| `QDRANT_URL` | Qdrant Cloud → Cluster → Endpoint |
| `QDRANT_API_KEY` | Qdrant Cloud → Cluster → API Key |
| `UPSTASH_REDIS_REST_URL` | Upstash Console → REST API → Endpoint *(Phase 3 worker / caching)* |
| `UPSTASH_REDIS_REST_TOKEN` | Upstash Console → REST API → Token *(Phase 3 worker / caching)* |
| `JWT_SECRET_KEY` | Generated 32-byte hex secret |
| `CORS_ORIGINS` | Vercel production domain (comma-separated) |
