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

## Phase 3 — Self-Healing Memory (Weeks 13–18) 🔜 NEXT UP

**Goal:** Memory stays accurate automatically — no manual cleanup needed.

- Celery worker infrastructure on Railway (`app/worker.py` + Upstash Redis)
- Conflict resolver (`conflict_resolver.py`) — `memory_conflicts` table + LLM judge detects and flags contradicting `memory_facts`
- Staleness TTL scoring (`staleness_detector.py`) — domain-aware decay sweeps (code 7d, decisions 30d, goals 90d)
- Memory consolidator (`consolidator.py`) — compresses old conversation episodes (`> 30 days`) into summaries cleanly
- Knowledge gap detector (`gap_detector.py`) — prompts users cleanly when retrieval confidence is low
- Memory health dashboard UI — coverage score, freshness percentage, unresolved conflict count, and resolution workflows

**Will Ship:** `memory_conflicts` table · conflict + self-healing health endpoints · RULE-3 (self-healing) active end-to-end.

---

## Phase 4 — Enterprise Scale (Weeks 19–26)

**Goal:** Production-ready multi-org platform with full RBAC and public API.

- Multi-tenancy — hard namespace isolation per org, Row Level Security (`rls.sql`)
- RBAC — owner, admin, member, viewer roles at org + project level
- Knowledge graph (Tier 4: Neo4j or PostgreSQL graph extension) — entity relationships (`+2` hops traversal)
- Public REST API — versioned, documented, rate-limited
- Python, JavaScript, and Go SDKs
- Self-hosted Helm chart — full Kubernetes deployment package

**Sub-sequencing note:** Build multi-tenancy + RBAC first (touches existing tables), knowledge graph second (additive to hybrid search), and public API + SDKs last.

---

## Phase 5 — Ecosystem (Weeks 27–36)

**Goal:** Integration hub — MemoryOS connects to every tool teams already use.

- GitHub integration — auto-ingest commits, PRs, issues
- Jira / Linear integration — link tickets to memory
- Notion integration — sync docs into semantic memory
- JetBrains + Neovim plugins
- Shared team memory + real-time collaboration
- SaaS billing (Stripe) + usage analytics dashboard

**Sequencing note:** Prioritize by validated user demand across Phases 1–4; sequence Stripe billing early when monetizing and real-time collaboration last.

---

## How to Use This File With Antigravity

- Start a focused session per phase or milestone, feeding `PRD.md` → `Architecture.md` → `Rules.md` → the active phase section above.
- Build strictly what belongs to the active phase without jumping ahead to Phase 4–5 systems.
- Update `Memory.md` and affected documentation files as work finishes so project memory stays accurate.
