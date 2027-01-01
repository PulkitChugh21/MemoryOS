"""
MemoryOS Backend — Conflict Resolver (Phase 3)
Detects contradicting facts within a project (via deterministic matching + LLM judge)
and resolves flagged conflicts by keeping Fact A, keeping Fact B, updating, or dismissing.
"""

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.db.models import MemoryConflict, MemoryFact
from app.llm.gemini_client import generate_fast_response

logger = get_logger("memory.self_healing.conflict_resolver")

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_OPPOSING_PAIRS = [
    ("use ", "do not use "),
    ("enable", "disable"),
    ("include", "exclude"),
    ("sql", "nosql"),
    ("monolith", "microservice"),
    ("rest", "graphql"),
    ("sync", "async"),
    ("mysql", "postgres"),
    ("mongodb", "postgres"),
]


def _normalize_label(text: str) -> str:
    tokens = _TOKEN_RE.findall((text or "").lower())
    return " ".join(tokens)


def _pair_key(a_id: uuid.UUID, b_id: uuid.UUID) -> tuple[str, str]:
    s1, s2 = str(a_id), str(b_id)
    return (s1, s2) if s1 <= s2 else (s2, s1)


def _heuristic_contradiction(fact_a: MemoryFact, fact_b: MemoryFact) -> tuple[bool, str, str]:
    """Fast deterministic check for obvious direct contradictions."""
    val_a = (fact_a.value or "").strip().lower()
    val_b = (fact_b.value or "").strip().lower()
    if not val_a or not val_b or val_a == val_b:
        return False, "contradiction", ""

    key_a = _normalize_label(fact_a.key)
    key_b = _normalize_label(fact_b.key)
    if key_a and key_a == key_b:
        return (
            True,
            "contradiction",
            f"Two stored facts share key '{fact_a.key}' with different values.",
        )

    tokens_a = set(key_a.split())
    tokens_b = set(key_b.split())
    if tokens_a and tokens_b and len(tokens_a & tokens_b) >= max(1, min(len(tokens_a), len(tokens_b))):
        if fact_a.fact_type == fact_b.fact_type and fact_a.fact_type in {"decision", "tech_stack", "goal", "preference"}:
            for left, right in _OPPOSING_PAIRS:
                if (left in val_a and right in val_b) or (right in val_a and left in val_b):
                    return (
                        True,
                        "contradiction",
                        f"Conflicting {fact_a.fact_type} guidance detected between '{fact_a.key}' and '{fact_b.key}'.",
                    )

    return False, "contradiction", ""


async def _llm_judge_pairs(candidates: list[tuple[MemoryFact, MemoryFact]]) -> list[dict]:
    """Use Gemini fast model to judge semantic contradictions among candidate pairs."""
    if not candidates:
        return []

    batch = candidates[:10]
    rendered = []
    for idx, (fa, fb) in enumerate(batch):
        rendered.append(
            f"Pair {idx}:\n"
            f"  A [{fa.fact_type}] {fa.key}: {fa.value[:300]}\n"
            f"  B [{fb.fact_type}] {fb.key}: {fb.value[:300]}"
        )

    prompt = (
        "You are a memory consistency judge for MemoryOS. Examine each pair of stored project facts "
        "and decide if they contradict each other or represent an outdated decision overriding the other.\n"
        "Only flag genuine contradictions or incompatible choices — NOT complementary tools/facts "
        "(e.g., React + FastAPI together is NOT a conflict; PostgreSQL vs MongoDB as primary DB IS a conflict).\n\n"
        + "\n".join(rendered)
        + "\n\nReturn ONLY a JSON array of objects for conflicting pairs:\n"
        '[{"pair_index": 0, "conflict_type": "contradiction|version_mismatch|outdated_override", "description": "brief explanation"}]\n'
        "If none conflict, return: []"
    )

    try:
        raw = await generate_fast_response(prompt=prompt, max_output_tokens=1024, temperature=0.1)
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            lines = [ln for ln in cleaned.split("\n") if not ln.strip().startswith("```")]
            cleaned = "\n".join(lines).strip()
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, list) else []
    except Exception as e:
        logger.warning("conflict_llm_judge_skipped", error=str(e)[:150])
        return []


async def detect_project_conflicts(
    db: AsyncSession,
    project_id: uuid.UUID,
    use_llm_judge: bool = True,
) -> int:
    """
    Scan active project facts for contradictions and insert new MemoryConflict rows.
    Idempotent: never creates duplicate conflicts for the same fact pair.
    """
    facts_res = await db.execute(
        select(MemoryFact)
        .where(
            MemoryFact.project_id == project_id,
            MemoryFact.is_stale == False,  # noqa: E712
        )
        .order_by(MemoryFact.updated_at.desc())
        .limit(120)
    )
    facts = list(facts_res.scalars().all())
    if len(facts) < 2:
        return 0

    existing_res = await db.execute(
        select(MemoryConflict).where(MemoryConflict.project_id == project_id)
    )
    seen_pairs = {_pair_key(c.fact_a_id, c.fact_b_id) for c in existing_res.scalars().all()}

    created = 0
    llm_candidates: list[tuple[MemoryFact, MemoryFact]] = []

    for i in range(len(facts)):
        for j in range(i + 1, len(facts)):
            fa, fb = facts[i], facts[j]
            pk = _pair_key(fa.id, fb.id)
            if pk in seen_pairs:
                continue

            is_conflict, ctype, desc = _heuristic_contradiction(fa, fb)
            if is_conflict:
                conflict = MemoryConflict(
                    id=uuid.uuid4(),
                    project_id=project_id,
                    conflict_type=ctype,
                    fact_a_id=fa.id,
                    fact_b_id=fb.id,
                    description=desc,
                    status="unresolved",
                    detected_at=datetime.now(timezone.utc),
                )
                db.add(conflict)
                seen_pairs.add(pk)
                created += 1
                continue

            # Candidate for LLM judge when keys share domain tokens or fact types match
            if fa.fact_type == fb.fact_type and fa.fact_type in {"decision", "tech_stack", "goal", "preference"}:
                ta = set(_normalize_label(fa.key).split())
                tb = set(_normalize_label(fb.key).split())
                if ta & tb or fa.fact_type == "decision":
                    llm_candidates.append((fa, fb))

    if use_llm_judge and llm_candidates:
        judgments = await _llm_judge_pairs(llm_candidates)
        for item in judgments:
            if not isinstance(item, dict):
                continue
            idx = item.get("pair_index")
            if not isinstance(idx, int) or idx < 0 or idx >= len(llm_candidates):
                continue
            fa, fb = llm_candidates[idx]
            pk = _pair_key(fa.id, fb.id)
            if pk in seen_pairs:
                continue
            ctype = str(item.get("conflict_type") or "contradiction")
            if ctype not in {"contradiction", "version_mismatch", "outdated_override"}:
                ctype = "contradiction"
            desc = str(item.get("description") or "Conflicting facts detected across project history.")[:1000]
            db.add(
                MemoryConflict(
                    id=uuid.uuid4(),
                    project_id=project_id,
                    conflict_type=ctype,
                    fact_a_id=fa.id,
                    fact_b_id=fb.id,
                    description=desc,
                    status="unresolved",
                    detected_at=datetime.now(timezone.utc),
                )
            )
            seen_pairs.add(pk)
            created += 1

    if created:
        await db.flush()
        logger.info("conflicts_detected", project_id=str(project_id), created=created)

    return created


async def list_project_conflicts(
    db: AsyncSession,
    project_id: uuid.UUID,
    status_filter: Optional[str] = None,
) -> list[MemoryConflict]:
    """List conflicts for a project with fact_a and fact_b preloaded."""
    query = (
        select(MemoryConflict)
        .options(selectinload(MemoryConflict.fact_a), selectinload(MemoryConflict.fact_b))
        .where(MemoryConflict.project_id == project_id)
        .order_by(MemoryConflict.detected_at.desc())
    )
    if status_filter == "unresolved":
        query = query.where(MemoryConflict.status == "unresolved")
    elif status_filter and status_filter != "all":
        query = query.where(MemoryConflict.status == status_filter)

    result = await db.execute(query)
    return list(result.scalars().all())


async def resolve_conflict(
    db: AsyncSession,
    project_id: uuid.UUID,
    conflict_id: uuid.UUID,
    action: str,
    merged_value: Optional[str] = None,
) -> Optional[MemoryConflict]:
    """Resolve an unresolved conflict scoped strictly to project_id."""
    result = await db.execute(
        select(MemoryConflict)
        .options(selectinload(MemoryConflict.fact_a), selectinload(MemoryConflict.fact_b))
        .where(
            MemoryConflict.id == conflict_id,
            MemoryConflict.project_id == project_id,
        )
    )
    conflict = result.scalar_one_or_none()
    if not conflict:
        return None

    now = datetime.now(timezone.utc)
    if action == "keep_a":
        if conflict.fact_b:
            conflict.fact_b.is_stale = True
            conflict.fact_b.updated_at = now
        conflict.status = "resolved_keep_a"
        conflict.resolution = f"Kept '{conflict.fact_a.key if conflict.fact_a else 'Fact A'}'; marked conflicting fact stale."
    elif action == "keep_b":
        if conflict.fact_a:
            conflict.fact_a.is_stale = True
            conflict.fact_a.updated_at = now
        conflict.status = "resolved_keep_b"
        conflict.resolution = f"Kept '{conflict.fact_b.key if conflict.fact_b else 'Fact B'}'; marked conflicting fact stale."
    elif action == "update":
        cleaned = (merged_value or "").strip()
        if conflict.fact_a and cleaned:
            conflict.fact_a.value = cleaned
            conflict.fact_a.is_stale = False
            conflict.fact_a.updated_at = now
        if conflict.fact_b:
            conflict.fact_b.is_stale = True
            conflict.fact_b.updated_at = now
        conflict.status = "updated"
        conflict.resolution = f"Updated fact to: {cleaned[:200]}"
    else:  # dismiss
        conflict.status = "dismissed"
        conflict.resolution = "Dismissed by user as non-conflicting."

    conflict.resolved_at = now
    await db.flush()
    logger.info("conflict_resolved", project_id=str(project_id), conflict_id=str(conflict_id), action=action)
    return conflict
