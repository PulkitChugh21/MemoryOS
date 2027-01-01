"""
MemoryOS Backend — Knowledge Gap Detector (Phase 3)
Surfaces low-confidence retrieval warnings in chat and proactive memory gaps
for the Memory Health Dashboard.
"""

from app.db.models import MemoryFact


def compute_retrieval_confidence(
    retrieved_chunks: list[dict],
    structured_facts: list[dict],
) -> float:
    """Compute bounded confidence score [0.0, 1.0] from retrieved chunks and facts."""
    chunk_score = 0.0
    if retrieved_chunks:
        best = max(float(c.get("combined_score", c.get("score", 0.0))) for c in retrieved_chunks)
        chunk_score = min(1.0, best * 1.4 + min(len(retrieved_chunks), 5) * 0.08)

    fact_score = min(0.45, len(structured_facts) * 0.05) if structured_facts else 0.0
    return round(min(1.0, max(chunk_score, fact_score)), 2)


def build_chat_gap_hint(
    query: str,
    retrieved_chunks: list[dict],
    structured_facts: list[dict],
) -> str | None:
    """
    Return a non-intrusive clarifying prompt when project history is sparse for a query.
    Returns None for trivial greetings or well-grounded turns.
    """
    words = [w for w in (query or "").strip().split() if w]
    if len(words) < 4:
        return None

    confidence = compute_retrieval_confidence(retrieved_chunks, structured_facts)
    if confidence >= 0.35:
        return None

    return (
        "Limited project context matched this topic yet — share any key specs, decisions, "
        "or relevant files so I can remember them accurately for future sessions."
    )


def detect_project_gaps(
    facts: list[MemoryFact],
    total_episodes: int,
    unresolved_conflicts: int,
) -> list[dict]:
    """Identify actionable memory gaps from a project's current facts and history."""
    gaps: list[dict] = []
    active_facts = [f for f in facts if not f.is_stale]
    present_types = {f.fact_type for f in active_facts}

    if unresolved_conflicts > 0:
        gaps.append({
            "topic": "Conflicting Memory Facts",
            "question": "Resolve flagged contradictions so the AI follows your latest architecture decisions.",
            "reason": f"{unresolved_conflicts} unresolved conflict(s) detected across stored project facts.",
            "severity": "high",
        })

    for oq in [f for f in active_facts if f.fact_type == "open_question"][:3]:
        gaps.append({
            "topic": f"Open Question: {oq.key}",
            "question": oq.value,
            "reason": "Tracked as an unresolved open question in structured memory.",
            "severity": "medium",
        })

    if total_episodes >= 2:
        if "tech_stack" not in present_types:
            gaps.append({
                "topic": "Missing Tech Stack",
                "question": "Which core languages, frameworks, and databases does this project use?",
                "reason": "Conversations exist, but no active tech_stack facts are recorded yet.",
                "severity": "medium",
            })
        if "goal" not in present_types:
            gaps.append({
                "topic": "Missing Project Goal",
                "question": "What is the main target milestone or outcome for this project?",
                "reason": "Recording a clear project goal keeps future suggestions aligned.",
                "severity": "low",
            })

    low_conf = [f for f in active_facts if (f.confidence or 0.0) < 0.65]
    if low_conf:
        sample = low_conf[0]
        gaps.append({
            "topic": f"Low-Confidence Fact: {sample.key}",
            "question": f"Please confirm if '{sample.key}: {sample.value[:120]}' is still accurate.",
            "reason": f"{len(low_conf)} active fact(s) have confidence below 65%.",
            "severity": "low",
        })

    return gaps[:6]
