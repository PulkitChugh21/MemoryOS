"""
MemoryOS Backend — Cross-Project Keyword Search & Targeted Recall

Searches strictly within projects owned by the authenticated user across:
1. Project metadata (name, description, tech_stack)
2. Structured memory (memory_facts keys and values)
3. Episodic memory (memory_episodes turn content)
4. File metadata & diffs (project_files filename, diff_summary) + Qdrant file chunks

Used by both GET /projects/search (workspace finder) and targeted cross-project
recall inside Chat (only retrieving projects matching the user's explicit search).
"""

import asyncio
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import distinct, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import MemoryEpisode, MemoryFact, Project, ProjectFile
from app.llm.embeddings import generate_query_embedding
from app.memory.episodic import plain_episode_text
from app.memory.retrieval import _count_tokens
from app.memory.semantic import scroll_file_chunks, search_similar

logger = get_logger("memory.project_search")

# Stop words stripped when deriving cross-project search terms from natural-language chat queries.
# Prevents broad account-dump prompts ("give me all info from my account") from matching everything.
_CHAT_STOP_WORDS = {
    "a", "about", "account", "across", "all", "already", "an", "and", "another", "any",
    "anything", "are", "as", "ask", "at", "be", "been", "belong", "belongs", "between",
    "build", "built", "by", "can", "chat", "chats", "choose", "chose", "chosen",
    "complete", "continue", "could", "create", "created", "data", "decide", "decided",
    "decision", "decisions", "detail", "details", "did", "do", "does", "done",
    "earlier", "entire", "every", "everything", "explain", "fetch", "file", "files",
    "find", "for", "forgot", "from", "full", "get", "give", "good", "great", "had",
    "has", "have", "hello", "help", "hey", "hi", "history", "how", "i", "if", "in",
    "info", "information", "into", "is", "it", "its", "know", "last", "list", "look",
    "made", "make", "me", "memories", "memory", "my", "name", "named", "need", "new",
    "no", "of", "ok", "okay", "old", "on", "only", "or", "other", "our", "overview",
    "particular", "past", "please", "previous", "prior", "project", "projects",
    "provide", "recall", "related", "remember", "remembered", "retrieve", "search",
    "session", "sessions", "share", "shared", "show", "some", "something", "specific",
    "stored", "stores", "summary", "tell", "thank", "thanks", "that", "the", "their",
    "them", "there", "these", "this", "those", "to", "topic", "use", "used", "using",
    "want", "was", "we", "were", "what", "when", "where", "which", "who", "whole",
    "why", "will", "with", "within", "work", "worked", "workspace", "workspaces",
    "would", "yes", "you", "your",
}

_EXPLICIT_CROSS_PROJECT_PHRASES = (
    "other project",
    "previous project",
    "earlier project",
    "old project",
    "past project",
    "another project",
    "prior project",
    "across project",
    "across my project",
    "which project",
    "find project",
    "find the project",
    "find my project",
    "search project",
    "search my project",
    "details of a project",
    "details of the project",
    "details of that project",
    "details about a project",
    "details about the project",
    "particular project",
    "forgot the project",
    "forgot project",
    "forgot what i named",
    "forgot what we named",
    "don't remember the name",
    "do not remember the name",
    "don't remember what i named",
    "continue a previous",
    "continue my previous",
    "continue the previous",
    "continue that project",
    "from my account",
    "in my account",
    "belongs to that account",
    "worked on",
    "100 project",
    "previous chat",
)

_RECALL_ACTION_WORDS = {
    "about", "continue", "decided", "decision", "details", "detail", "earlier", "find",
    "forgot", "history", "info", "information", "previous", "project", "projects", "recall",
    "remember", "search", "used", "using", "what", "where", "which",
}


def _escape_ilike(term: str) -> str:
    """Escape SQL LIKE wildcards so literal symbols like '_' or '%' match safely."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def extract_search_terms(query: str, for_chat: bool = False) -> list[str]:
    """
    Extract normalized, deduplicated search tokens from a user query.
    When for_chat=True, conversational filler and generic 'project/memory/account'
    stop words are removed so only concrete topics/keywords are searched.
    """
    cleaned = (query or "").strip()
    if not cleaned:
        return []

    raw_tokens = re.findall(r"[a-z0-9_.+#/-]+", cleaned.lower())
    seen: set[str] = set()
    terms: list[str] = []

    for tok in raw_tokens:
        tok = tok.strip(".,!?:;\"'()[]{}-/")
        if not tok:
            continue
        if for_chat and (tok in _CHAT_STOP_WORDS or len(tok) <= 1):
            continue
        if tok not in seen:
            seen.add(tok)
            terms.append(tok)

    return terms[:12]


def analyze_cross_project_intent(
    message: str,
    local_chunks: list[dict],
    local_facts: list[dict],
) -> tuple[bool, list[str], bool]:
    """
    Determine whether a chat turn should perform targeted cross-project search.

    Returns:
        (should_search, search_terms, explicit_cross_project_intent)
    """
    msg_lower = (message or "").strip().lower()
    if not msg_lower:
        return False, [], False

    explicit = any(phrase in msg_lower for phrase in _EXPLICIT_CROSS_PROJECT_PHRASES) or bool(
        re.search(r"\b(previous|earlier|old|past|other|another)\s+projects?\b", msg_lower)
        or re.search(r"\bprojects?\s+(named|called|where|using|with|about|on|related)\b", msg_lower)
    )

    terms = extract_search_terms(message, for_chat=True)
    if explicit:
        return True, terms, True

    if terms:
        tokens = set(re.findall(r"[a-z0-9']+", msg_lower))
        has_recall_cue = bool(tokens & _RECALL_ACTION_WORDS) or (
            "did i" in msg_lower or "did we" in msg_lower or "we used" in msg_lower or "we built" in msg_lower
        )
        if has_recall_cue:
            local_text = " ".join(
                [c.get("content", "") for c in local_chunks]
                + [f"{f.get('key', '')} {f.get('value', '')}" for f in local_facts]
            ).lower()
            has_local_term_match = any(t in local_text for t in terms)
            if not has_local_term_match:
                return True, terms, False

    return False, terms, False


def _make_snippet(text: str, terms: list[str], max_len: int = 180) -> str:
    """Extract a concise snippet centered around the first matched term."""
    clean = " ".join((text or "").split())
    if len(clean) <= max_len:
        return clean

    lower = clean.lower()
    hit_pos = -1
    for term in terms:
        pos = lower.find(term)
        if pos != -1 and (hit_pos == -1 or pos < hit_pos):
            hit_pos = pos

    if hit_pos == -1 or hit_pos < max_len // 2:
        return clean[:max_len].rstrip() + "..."

    start = max(0, hit_pos - 55)
    end = min(len(clean), start + max_len)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end].strip()}{suffix}"


def _matched_terms_in_text(text: str, terms: list[str]) -> list[str]:
    lower = (text or "").lower()
    return [t for t in terms if t in lower]


def _ilike_or(column, terms: list[str]):
    return or_(*(column.ilike(f"%{_escape_ilike(t)}%", escape="\\") for t in terms))


async def search_user_projects(
    db: AsyncSession,
    user_id: str,
    query: str,
    terms: Optional[list[str]] = None,
    limit: int = 20,
    exclude_project_id: Optional[uuid.UUID] = None,
    query_vector: Optional[list[float]] = None,
    use_qdrant_files: bool = True,
    use_semantic_fallback: bool = False,
) -> list[dict[str, Any]]:
    """
    Search all active projects owned by user_id across metadata, facts, episodes,
    file metadata/diffs, and Qdrant file chunks. Never exposes other users' projects.
    """
    uid = uuid.UUID(user_id)
    search_terms = terms if terms is not None else extract_search_terms(query, for_chat=False)
    if not search_terms:
        return []

    raw_phrase = " ".join((query or "").strip().lower().split())

    proj_stmt = (
        select(Project)
        .where(Project.owner_id == uid, Project.status != "deleted")
        .order_by(Project.updated_at.desc())
    )
    if exclude_project_id is not None:
        proj_stmt = proj_stmt.where(Project.id != exclude_project_id)

    proj_res = await db.execute(proj_stmt)
    user_projects = list(proj_res.scalars().all())
    if not user_projects:
        return []

    projects_by_id: dict[uuid.UUID, Project] = {p.id: p for p in user_projects}
    allowed_ids = list(projects_by_id.keys())

    # Per-project accumulators
    hits: dict[uuid.UUID, dict[str, Any]] = {}

    def _ensure_hit(pid: uuid.UUID) -> dict[str, Any]:
        if pid not in hits:
            hits[pid] = {
                "project": projects_by_id[pid],
                "matched_terms": set(),
                "score": 0.0,
                "match_counts": {"metadata": 0, "facts": 0, "episodes": 0, "files": 0},
                "snippets": [],
                "seen_snippets": set(),
            }
        return hits[pid]

    def _add_snippet(entry: dict[str, Any], source_type: str, label: str, text: str, ts: Optional[datetime] = None):
        if len(entry["snippets"]) >= 4:
            return
        snip = _make_snippet(text, search_terms)
        dedupe_key = (source_type, label, snip[:80])
        if snip and dedupe_key not in entry["seen_snippets"]:
            entry["seen_snippets"].add(dedupe_key)
            entry["snippets"].append({
                "source_type": source_type,
                "label": label,
                "snippet": snip,
                "timestamp": ts,
            })

    # 1. Project metadata (name, description, tech_stack) — in memory over loaded owner rows
    for p in user_projects:
        name_hits = _matched_terms_in_text(p.name, search_terms)
        desc_hits = _matched_terms_in_text(p.description or "", search_terms)
        stack_list = [str(s) for s in (p.tech_stack or [])]
        stack_joined = ", ".join(stack_list)
        stack_hits = _matched_terms_in_text(stack_joined, search_terms)

        if name_hits or desc_hits or stack_hits:
            entry = _ensure_hit(p.id)
            if name_hits:
                entry["matched_terms"].update(name_hits)
                entry["match_counts"]["metadata"] += 1
                bonus = 12.0 if (raw_phrase and raw_phrase in p.name.lower()) else 8.0
                entry["score"] += bonus * len(name_hits)
                _add_snippet(entry, "metadata", "Project Name", p.name, p.updated_at)
            if stack_hits:
                entry["matched_terms"].update(stack_hits)
                entry["match_counts"]["metadata"] += 1
                entry["score"] += 6.0 * len(stack_hits)
                _add_snippet(entry, "tech_stack", "Tech Stack", stack_joined, p.updated_at)
            if desc_hits:
                entry["matched_terms"].update(desc_hits)
                entry["match_counts"]["metadata"] += 1
                entry["score"] += 4.5 * len(desc_hits)
                _add_snippet(entry, "metadata", "Description", p.description or "", p.updated_at)

    # 2. Structured facts (SQL across all owned projects)
    fact_stmt = (
        select(MemoryFact)
        .where(
            MemoryFact.project_id.in_(allowed_ids),
            MemoryFact.is_stale == False,  # noqa: E712
            or_(_ilike_or(MemoryFact.key, search_terms), _ilike_or(MemoryFact.value, search_terms)),
        )
        .order_by(MemoryFact.updated_at.desc())
        .limit(400)
    )
    fact_res = await db.execute(fact_stmt)
    for fact in fact_res.scalars().all():
        combined_text = f"[{fact.fact_type}] {fact.key}: {fact.value}"
        m_terms = _matched_terms_in_text(combined_text, search_terms)
        if not m_terms:
            continue
        entry = _ensure_hit(fact.project_id)
        entry["matched_terms"].update(m_terms)
        entry["match_counts"]["facts"] += 1
        entry["score"] += 4.0 * len(m_terms)
        _add_snippet(entry, "fact", f"{fact.fact_type}: {fact.key}", fact.value, fact.updated_at)

    # 3. File metadata + diffs (SQL across all owned projects)
    file_stmt = (
        select(ProjectFile)
        .where(
            ProjectFile.project_id.in_(allowed_ids),
            or_(
                _ilike_or(ProjectFile.filename, search_terms),
                _ilike_or(ProjectFile.diff_summary, search_terms),
            ),
        )
        .order_by(ProjectFile.uploaded_at.desc())
        .limit(300)
    )
    file_res = await db.execute(file_stmt)
    for pf in file_res.scalars().all():
        combined_text = f"{pf.filename} {pf.diff_summary or ''}"
        m_terms = _matched_terms_in_text(combined_text, search_terms)
        if not m_terms:
            continue
        entry = _ensure_hit(pf.project_id)
        entry["matched_terms"].update(m_terms)
        entry["match_counts"]["files"] += 1
        entry["score"] += 3.5 * len(m_terms)
        detail = f"{pf.filename} (v{pf.version})" + (f" — {pf.diff_summary}" if pf.diff_summary else "")
        _add_snippet(entry, "file", pf.filename, detail, pf.uploaded_at)

    # 4. Episodic chat history (SQL across all owned projects, verifying decoded text)
    ep_stmt = (
        select(MemoryEpisode)
        .where(
            MemoryEpisode.project_id.in_(allowed_ids),
            _ilike_or(MemoryEpisode.content, search_terms),
        )
        .order_by(MemoryEpisode.created_at.desc())
        .limit(400)
    )
    ep_res = await db.execute(ep_stmt)
    for ep in ep_res.scalars().all():
        clean_ep = plain_episode_text(ep.content)
        m_terms = _matched_terms_in_text(clean_ep, search_terms)
        if not m_terms:
            continue
        entry = _ensure_hit(ep.project_id)
        entry["matched_terms"].update(m_terms)
        entry["match_counts"]["episodes"] += 1
        entry["score"] += 2.0 * len(m_terms)
        _add_snippet(entry, "episode", f"{ep.role} message", clean_ep, ep.created_at)

    # 5. Qdrant uploaded file chunk contents (ONLY for owned projects that have chunk_count > 0)
    if use_qdrant_files:
        file_proj_stmt = (
            select(distinct(ProjectFile.project_id))
            .where(
                ProjectFile.project_id.in_(allowed_ids),
                ProjectFile.is_current == True,  # noqa: E712
                ProjectFile.chunk_count > 0,
            )
        )
        fp_res = await db.execute(file_proj_stmt)
        file_project_ids = [row[0] for row in fp_res.all()]

        if file_project_ids:
            sem = asyncio.Semaphore(10)

            async def _scan_file_chunks(pid: uuid.UUID):
                async with sem:
                    chunks = await scroll_file_chunks(pid, limit=120)
                    return pid, chunks

            scanned = await asyncio.gather(*(_scan_file_chunks(pid) for pid in file_project_ids[:40]))
            for pid, chunks in scanned:
                for chunk in chunks:
                    text_block = f"{chunk.get('filename', '')} {chunk.get('content', '')}"
                    m_terms = _matched_terms_in_text(text_block, search_terms)
                    if not m_terms:
                        continue
                    entry = _ensure_hit(pid)
                    entry["matched_terms"].update(m_terms)
                    entry["match_counts"]["files"] += 1
                    entry["score"] += 2.5 * len(m_terms)
                    fname = chunk.get("filename") or "Uploaded file"
                    _add_snippet(entry, "file", fname, chunk.get("content", ""), None)

    # 6. Optional semantic fallback ONLY when keyword + file matching found nothing
    if use_semantic_fallback and not hits:
        vec = query_vector if query_vector is not None else await generate_query_embedding(query)
        if vec:
            sem = asyncio.Semaphore(8)

            async def _vec_search(p: Project):
                async with sem:
                    res = await search_similar(p.id, vec, top_k=3, score_threshold=0.46)
                    return p.id, res

            vec_results = await asyncio.gather(*(_vec_search(p) for p in user_projects[:25]))
            for pid, matches in vec_results:
                if not matches:
                    continue
                entry = _ensure_hit(pid)
                top_hit = matches[0]
                entry["score"] += float(top_hit.get("score", 0.5)) * 10.0
                src = top_hit.get("source_type", "conversation")
                bucket = "files" if src == "file" else "episodes"
                entry["match_counts"][bucket] += len(matches)
                label = top_hit.get("filename") or f"{src} match"
                _add_snippet(entry, src, label, top_hit.get("content", ""), None)

    if not hits:
        return []

    # Weight score strongly by distinct search term coverage + recency tie-breaker
    now = datetime.now(timezone.utc)
    ranked: list[dict[str, Any]] = []
    max_term_coverage = max((len(e["matched_terms"]) for e in hits.values()), default=0)

    for pid, entry in hits.items():
        term_cov = len(entry["matched_terms"])
        # When stronger multi-term matches exist, avoid cluttering with weak single-term hits
        # unless query has <= 2 terms.
        if len(search_terms) >= 3 and max_term_coverage >= 2 and term_cov == 1:
            continue

        proj = entry["project"]
        updated = proj.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        age_days = max(0.0, (now - updated).total_seconds() / 86400.0)
        recency_tiebreak = 1.0 / (1.0 + age_days / 30.0)

        final_score = round((term_cov * 20.0) + min(entry["score"], 40.0) + recency_tiebreak, 3)
        ranked.append({
            "project": proj,
            "score": final_score,
            "term_coverage": term_cov,
            "match_counts": entry["match_counts"],
            "matches": entry["snippets"],
        })

    ranked.sort(
        key=lambda item: (item["term_coverage"], item["score"], item["project"].updated_at),
        reverse=True,
    )
    return ranked[:limit]


async def retrieve_cross_project_context(
    db: AsyncSession,
    user_id: str,
    current_project_id: uuid.UUID,
    query: str,
    terms: list[str],
    query_vector: Optional[list[float]] = None,
    max_projects: int = 3,
    token_budget: int = 3000,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Retrieve targeted project context ONLY from projects owned by user_id that match
    the searched terms (never dumping unmatched projects from the user's account).

    Returns:
        (prompt_sections, ui_matches)
    """
    if not terms:
        return [], []

    matched = await search_user_projects(
        db=db,
        user_id=user_id,
        query=query,
        terms=terms,
        limit=max_projects,
        exclude_project_id=current_project_id,
        query_vector=query_vector,
        use_qdrant_files=True,
        use_semantic_fallback=True,
    )
    if not matched:
        return [], []

    matched_ids = [item["project"].id for item in matched]

    # Load full project facts, active files, and relevant episodes sequentially on this session
    facts_res = await db.execute(
        select(MemoryFact)
        .where(MemoryFact.project_id.in_(matched_ids), MemoryFact.is_stale == False)  # noqa: E712
        .order_by(MemoryFact.confidence.desc(), MemoryFact.updated_at.desc())
        .limit(90)
    )
    files_res = await db.execute(
        select(ProjectFile)
        .where(ProjectFile.project_id.in_(matched_ids), ProjectFile.is_current == True)  # noqa: E712
        .order_by(ProjectFile.uploaded_at.desc())
        .limit(45)
    )
    eps_res = await db.execute(
        select(MemoryEpisode)
        .where(MemoryEpisode.project_id.in_(matched_ids))
        .order_by(MemoryEpisode.created_at.desc())
        .limit(60)
    )

    facts_by_proj: dict[uuid.UUID, list[MemoryFact]] = {pid: [] for pid in matched_ids}
    for f in facts_res.scalars().all():
        facts_by_proj[f.project_id].append(f)

    files_by_proj: dict[uuid.UUID, list[ProjectFile]] = {pid: [] for pid in matched_ids}
    for pf in files_res.scalars().all():
        files_by_proj[pf.project_id].append(pf)

    eps_by_proj: dict[uuid.UUID, list[tuple[MemoryEpisode, str]]] = {pid: [] for pid in matched_ids}
    for ep in eps_res.scalars().all():
        clean = plain_episode_text(ep.content)
        if clean:
            eps_by_proj[ep.project_id].append((ep, clean))

    sections: list[dict[str, Any]] = []
    ui_matches: list[dict[str, Any]] = []
    used_tokens = 0

    for item in matched:
        proj: Project = item["project"]
        pid = proj.id

        # Prioritize facts and episodes matching search terms, while keeping general project facts
        proj_facts = sorted(
            facts_by_proj.get(pid, []),
            key=lambda f: (
                len(_matched_terms_in_text(f"{f.key} {f.value}", terms)),
                f.confidence,
            ),
            reverse=True,
        )[:15]

        proj_files = files_by_proj.get(pid, [])[:10]

        raw_eps = eps_by_proj.get(pid, [])
        scored_eps = sorted(
            raw_eps,
            key=lambda pair: (
                len(_matched_terms_in_text(pair[1], terms)),
                pair[0].created_at,
            ),
            reverse=True,
        )[:8]
        # Re-order selected turns chronologically for coherent reading
        scored_eps.sort(key=lambda pair: pair[0].created_at)

        snippet_texts = [
            f"{m['label']}: {m['snippet']}"
            for m in item.get("matches", [])
            if m.get("source_type") == "file"
        ][:3]

        sec = {
            "project_id": str(pid),
            "project_name": proj.name,
            "project_type": proj.project_type,
            "description": proj.description or "",
            "tech_stack": [str(t) for t in (proj.tech_stack or [])],
            "updated_at": proj.updated_at.isoformat() if proj.updated_at else "",
            "facts": [
                {
                    "fact_type": f.fact_type,
                    "key": f.key,
                    "value": f.value,
                    "confidence": f.confidence,
                }
                for f in proj_facts
            ],
            "files": [
                {
                    "filename": pf.filename,
                    "version": pf.version,
                    "diff_summary": pf.diff_summary or "",
                }
                for pf in proj_files
            ],
            "episodes": [
                {
                    "role": ep.role,
                    "content": clean[:450] + ("..." if len(clean) > 450 else ""),
                    "created_at": ep.created_at.strftime("%Y-%m-%d") if ep.created_at else "",
                }
                for ep, clean in scored_eps
            ],
            "file_snippets": snippet_texts,
        }

        approx_text = " ".join([
            proj.name,
            proj.description or "",
            *(f"{f['key']} {f['value']}" for f in sec["facts"]),
            *(f"{e['content']}" for e in sec["episodes"]),
            *snippet_texts,
        ])
        sec_tokens = _count_tokens(approx_text)
        if used_tokens > 0 and used_tokens + sec_tokens > token_budget:
            break
        used_tokens += sec_tokens
        sections.append(sec)

        match_sources = [k for k, v in item["match_counts"].items() if v > 0]
        first_snip = item["matches"][0]["snippet"] if item.get("matches") else (proj.description or "")
        ui_matches.append({
            "project_id": pid,
            "project_name": proj.name,
            "match_sources": match_sources,
            "snippet": first_snip[:160],
        })

    return sections, ui_matches
