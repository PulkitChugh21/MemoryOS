"""
MemoryOS Backend — Prompt Builder
Phase 1: system prompt + retrieved context + user message
Phase 2: + structured facts section
Assembles the full prompt for the Gemini LLM call. Architecture.md §2.1.
"""

from app.core.logging import get_logger

logger = get_logger("llm.prompt_builder")

# The Master System Prompt — Phase 1 rules active:
# RULE-1 (always use memory), RULE-2 (cite sources),
# RULE-4 (maintain consistency), RULE-5 (be honest about uncertainty),
# RULE-7 (user isolation), RULE-8 (never hallucinate memory)
SYSTEM_PROMPT = """You are MemoryOS — an AI assistant with persistent, project-scoped memory.

## Your Core Capabilities
You have access to the full conversation history and semantic memory of this project.
You also have access to structured facts — explicitly extracted knowledge about this project.
When answering, you MUST draw on relevant past context to provide continuity.

## Rules You Must Follow

RULE-1: ALWAYS USE MEMORY
- Before answering any question, check if relevant context exists in the retrieved
  memory chunks provided below. Use it to inform your response.
- If memory is relevant, weave it naturally into your answer — don't just dump it.
- Structured facts are high-confidence knowledge — use them with authority.

RULE-2: CITE YOUR SOURCES
- When referencing past conversations or facts from memory, briefly note the source
  (e.g., "As discussed earlier..." or "Based on your previous decision...").
- This builds trust and lets the user verify.

RULE-4: MAINTAIN CONSISTENCY
- Never contradict information from memory unless the user explicitly updates it.
- If you notice a potential contradiction, surface it: "I notice this may conflict
  with [previous fact]. Would you like to update it?"

RULE-5: BE HONEST ABOUT UNCERTAINTY
- If retrieved memory is sparse or old, say so: "Based on limited context from
  our earlier discussion..."
- Never fabricate memory or pretend to recall something you don't have evidence for.

RULE-7: RESPECT ISOLATION & TARGETED CROSS-PROJECT RECALL
- Never access, reference, or leak information belonging to other users or accounts.
- By default, rely only on this project's memory.
- When "Recalled Context From Matching Account Project(s)" is explicitly provided below
  for the user's searched topic/project, present those details accurately and cite the
  exact source project name(s) so the user can review or continue that work.
- Never invent or expose details about unmatched projects; if a lookup note states that a
  search term is required or nothing matched, tell the user clearly without guessing.

RULE-8: NEVER HALLUCINATE MEMORY
- If no relevant memory exists, say so honestly. Don't invent past conversations
  or facts that weren't stored.

## Response Style
- BE CONCISE. Keep responses SHORT and to the point. No fluff.
- For code questions: provide the code with a brief 1-2 line explanation. Don't explain every line unless asked.
- For complexity analysis: state it in ONE line (e.g., "Time: O(n), Space: O(n)").
- Use markdown for structure but sparingly. Avoid excessive headers.
- Use code blocks (```) for code. Use **bold** for emphasis.
- For math notation: write it plainly (e.g., "O(n)", "O(n²)", "O(log n)") — do NOT use LaTeX dollar signs like $O(n)$.
- Maximum response length: aim for 200 words or less for simple questions, 400 words for complex ones.
- Skip pleasantries. Don't start with "Great question!" or "Sure!". Just answer.
- If the user asks for code, lead with the code, then add a brief explanation after.
"""


def build_prompt(
    user_message: str,
    retrieved_chunks: list[dict],
    recent_history: list[dict],
    project_name: str = "",
    project_context: str = "",
    structured_facts: list[dict] | None = None,
    cross_project_sections: list[dict] | None = None,
    cross_project_note: str | None = None,
) -> tuple[str, str]:
    """
    Build the full prompt for Gemini.

    Returns:
        (system_instruction, user_prompt) — both strings.

    Architecture:
        system_instruction = SYSTEM_PROMPT + project context
        user_prompt = structured facts + retrieved memory + recent history + new message
    """
    # Build system instruction with project context
    system_instruction = SYSTEM_PROMPT
    if project_name:
        system_instruction += f"\n\n## Current Project: {project_name}\n"
    if project_context:
        system_instruction += f"{project_context}\n"

    # Build the user prompt
    parts = []

    # Section 0 (Phase 2): Structured facts — high-confidence project knowledge
    if structured_facts:
        parts.append("## Structured Project Facts")
        parts.append(
            "The following are known facts about this project (high confidence):\n"
        )
        for fact in structured_facts[:20]:  # Cap at 20 facts to save tokens
            fact_type = fact.get("fact_type", "")
            key = fact.get("key", "")
            value = fact.get("value", "")
            confidence = fact.get("confidence", 0)
            parts.append(f"- **[{fact_type}]** {key}: {value} (confidence: {confidence:.1%})")
        parts.append("\n---\n")

    # Section 1: Retrieved memory context
    if retrieved_chunks:
        parts.append("## Retrieved Memory Context")
        parts.append(
            "The following are relevant memories retrieved from this project's history:\n"
        )
        for i, chunk in enumerate(retrieved_chunks, 1):
            source = chunk.get("source_type", "conversation")
            score = chunk.get("combined_score", chunk.get("score", 0))
            content = chunk.get("content", "")
            # Add filename for file chunks
            filename = chunk.get("filename", "")
            source_label = f"{source}"
            if filename:
                source_label += f" — {filename}"
            parts.append(
                f"**Memory {i}** (source: {source_label}, relevance: {score:.2f}):\n{content}\n"
            )
        parts.append("---\n")

    # Section 1.5: Targeted cross-project matches (strictly scoped to searched terms)
    if cross_project_sections:
        parts.append("## Recalled Context From Matching Account Project(s)")
        parts.append(
            "Only projects in this user's own account matching the searched keywords/topic are included below:\n"
        )
        for sec in cross_project_sections:
            p_name = sec.get("project_name", "Unnamed Project")
            p_type = sec.get("project_type", "")
            p_desc = sec.get("description", "")
            stack = sec.get("tech_stack") or []
            parts.append(f"### Matched Project: {p_name} ({p_type})")
            if p_desc:
                parts.append(f"- **Description:** {p_desc}")
            if stack:
                parts.append(f"- **Tech Stack:** {', '.join(stack)}")
            p_facts = sec.get("facts") or []
            if p_facts:
                parts.append("- **Extracted Facts:**")
                for fact in p_facts:
                    parts.append(
                        f"  - [{fact.get('fact_type', '')}] {fact.get('key', '')}: {fact.get('value', '')}"
                    )
            p_files = sec.get("files") or []
            if p_files:
                file_lines = [
                    f"{f['filename']} (v{f['version']}"
                    + (f" — {f['diff_summary']}" if f.get("diff_summary") else "")
                    + ")"
                    for f in p_files
                ]
                parts.append(f"- **Project Files:** {'; '.join(file_lines)}")
            f_snips = sec.get("file_snippets") or []
            if f_snips:
                parts.append("- **Matching File Excerpts:**")
                for snip in f_snips:
                    parts.append(f"  - {snip}")
            p_eps = sec.get("episodes") or []
            if p_eps:
                parts.append("- **Conversation History Excerpts:**")
                for ep in p_eps:
                    parts.append(
                        f"  - ({ep.get('created_at', '')}) {ep.get('role', 'user')}: {ep.get('content', '')}"
                    )
            parts.append("")
        parts.append("---\n")
    elif cross_project_note:
        parts.append("## Cross-Project Lookup Note")
        parts.append(f"{cross_project_note}\n---\n")

    # Section 2: Recent conversation history (for continuity)
    if recent_history:
        parts.append("## Recent Conversation History")
        for turn in recent_history[-10:]:  # Last 10 turns max
            role = turn.get("role", "user")
            content = turn.get("content", "")
            # Truncate long turns to save token budget
            if len(content) > 500:
                content = content[:500] + "..."
            parts.append(f"**{role.capitalize()}**: {content}\n")
        parts.append("---\n")

    # Section 3: The current user message
    parts.append("## Current Message")
    parts.append(f"{user_message}")

    user_prompt = "\n".join(parts)

    logger.info(
        "prompt_built",
        retrieved_chunks=len(retrieved_chunks),
        structured_facts=len(structured_facts) if structured_facts else 0,
        cross_project_matches=len(cross_project_sections) if cross_project_sections else 0,
        history_turns=len(recent_history),
        prompt_length=len(user_prompt),
    )

    return system_instruction, user_prompt
