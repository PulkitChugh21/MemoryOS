"""
MemoryOS Backend — Fact Extractor
Uses Gemini to extract structured facts from conversation turns and uploaded files.
Phase 2: Runs after each chat response / file upload (non-blocking).
"""

import json

from app.core.logging import get_logger
from app.llm.gemini_client import generate_fast_response

logger = get_logger("llm.fact_extractor")

CONVERSATION_FACT_TYPES = {
    "decision", "preference", "entity", "tech_stack",
    "goal", "milestone", "open_question",
}

FILE_FACT_TYPES = CONVERSATION_FACT_TYPES | {"file_fact"}

EXTRACTION_PROMPT = """You are a fact extraction engine for MemoryOS. Analyze the conversation turn below and extract any durable facts, decisions, preferences, or entities mentioned.

## Rules
- Only extract facts that would be useful to remember across sessions
- Don't extract trivial or transient information (greetings, filler)
- Each fact must have a clear type, key, and value
- Set confidence between 0.5 (uncertain/implied) and 1.0 (explicitly stated)
- If no durable facts exist, return an empty array

## Fact Types
- "decision": A choice or decision that was made (e.g., "Use PostgreSQL for the database")
- "preference": A user preference (e.g., "Prefers dark mode")
- "entity": A named entity relevant to the project (e.g., person, tool, service)
- "tech_stack": Technology, framework, or tool being used
- "goal": A project goal or objective
- "milestone": A completed or planned milestone
- "open_question": An unresolved question that needs answering

## Output Format
Return ONLY a JSON array. Each element:
{
  "fact_type": "decision|preference|entity|tech_stack|goal|milestone|open_question",
  "key": "short descriptive label",
  "value": "the fact content",
  "confidence": 0.5 to 1.0
}

If no facts found, return: []

## Conversation Turn

**User:** {user_message}

**Assistant:** {assistant_response}

Extract facts now (JSON array only, no markdown fences):"""


def _parse_facts_json(raw_text: str, valid_types: set[str]) -> list[dict]:
    """Strip optional markdown code fences and validate extracted facts list."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = [line for line in cleaned.split("\n") if not line.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()

    facts = json.loads(cleaned)
    if not isinstance(facts, list):
        return []

    valid_facts = []
    for fact in facts:
        if (
            isinstance(fact, dict)
            and fact.get("fact_type") in valid_types
            and fact.get("key")
            and fact.get("value")
        ):
            valid_facts.append({
                "fact_type": fact["fact_type"],
                "key": str(fact["key"])[:500],
                "value": str(fact["value"]),
                "confidence": min(max(float(fact.get("confidence", 0.7)), 0.0), 1.0),
            })
    return valid_facts


async def _run_fact_extraction(prompt: str, valid_types: set[str], label: str) -> list[dict]:
    """Shared non-blocking JSON fact extraction runner."""
    try:
        raw_text = await generate_fast_response(
            prompt=prompt,
            max_output_tokens=2048,
            temperature=0.1,
        )
        valid_facts = _parse_facts_json(raw_text, valid_types)
        logger.info("facts_extracted", source=label, total_valid=len(valid_facts))
        return valid_facts
    except json.JSONDecodeError as e:
        logger.warning("fact_extraction_json_error", source=label, error=str(e)[:150])
        return []
    except Exception as e:
        logger.warning("fact_extraction_error", source=label, error=str(e)[:150])
        return []


async def extract_facts(user_message: str, assistant_response: str) -> list[dict]:
    """Extract structured facts from a conversation turn."""
    # Use literal replacement instead of .format() because JSON schema braces appear in prompt
    prompt = (
        EXTRACTION_PROMPT
        .replace("{user_message}", user_message[:3000])
        .replace("{assistant_response}", assistant_response[:3000])
    )
    return await _run_fact_extraction(prompt, CONVERSATION_FACT_TYPES, "conversation")


async def extract_facts_from_file(filename: str, file_content: str) -> list[dict]:
    """Extract structured facts from uploaded file content."""
    prompt = f"""You are a fact extraction engine. Analyze the file below and extract any durable facts.

## File: {filename}

## Content (truncated):
{file_content[:5000]}

## Rules
- Extract technology choices, configuration values, dependencies, and key decisions
- For package.json/requirements.txt: extract tech_stack facts
- For config files: extract relevant settings as preferences
- For markdown docs: extract decisions and goals
- Set confidence based on how explicit the information is

## Output Format
Return ONLY a JSON array. Each element:
{{"fact_type": "decision|preference|entity|tech_stack|goal|milestone|open_question|file_fact", "key": "label", "value": "content", "confidence": 0.5 to 1.0}}

If no facts found, return: []

Extract facts now (JSON array only, no markdown fences):"""
    return await _run_fact_extraction(prompt, FILE_FACT_TYPES, f"file:{filename}")
