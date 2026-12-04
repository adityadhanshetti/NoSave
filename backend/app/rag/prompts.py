"""Re-exports prompts for the RAG package."""
from app.core.prompts import (
    RAG_SYSTEM_PROMPT,
    GENERAL_SYSTEM_PROMPT,
    RAG_PROMPT_TEMPLATE,
    INTENT_EXTRACTION_PROMPT,
    INTENT_SYLLABUS_PROMPT,
    INTENT_COMPARISON_PROMPT,
    get_intent_prompt_extension,
)

__all__ = [
    "RAG_SYSTEM_PROMPT",
    "GENERAL_SYSTEM_PROMPT",
    "RAG_PROMPT_TEMPLATE",
    "INTENT_EXTRACTION_PROMPT",
    "INTENT_SYLLABUS_PROMPT",
    "INTENT_COMPARISON_PROMPT",
    "get_intent_prompt_extension",
]
