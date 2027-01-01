"""MemoryOS Backend — Phase 3 Self-Healing Memory Engine."""

from app.memory.self_healing.conflict_resolver import (
    detect_project_conflicts,
    list_project_conflicts,
    resolve_conflict,
)
from app.memory.self_healing.consolidator import consolidate_project_episodes
from app.memory.self_healing.gap_detector import (
    build_chat_gap_hint,
    compute_retrieval_confidence,
    detect_project_gaps,
)
from app.memory.self_healing.health_service import (
    compute_project_health,
    run_project_self_healing,
)
from app.memory.self_healing.staleness_detector import sweep_project_staleness

__all__ = [
    "build_chat_gap_hint",
    "compute_project_health",
    "compute_retrieval_confidence",
    "consolidate_project_episodes",
    "detect_project_conflicts",
    "detect_project_gaps",
    "list_project_conflicts",
    "resolve_conflict",
    "run_project_self_healing",
    "sweep_project_staleness",
]
