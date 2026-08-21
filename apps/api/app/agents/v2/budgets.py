"""Hard execution and publication budgets for V2 (Fast / Adaptive / Deep)."""

from __future__ import annotations

from typing import Any, Literal

ExecutionMode = Literal["fast", "adaptive", "deep"]

# Global caps (hard safety net)
MAX_RESEARCH_ROUNDS = 2
MAX_TOTAL_TOOL_CALLS = 4
MAX_REPAIR_ATTEMPTS = 1

MAX_EVIDENCE_ITEMS = 12
MAX_EVIDENCE_TOKENS = 8000
MAX_TRACE_EVENTS = 50

# Seminar-tuned: still grounded, less false-fail on long multi-claim answers.
MIN_CITATION_COVERAGE = 0.70
MIN_WEIGHTED_SUPPORT = 0.72
MIN_QUERY_RELEVANCE = 0.18

# CRAG-lite grade thresholds (starting points — tune via eval harness)
GRADE_CORRECT_SCORE = 0.35
GRADE_CORRECT_SUBJECT = 0.25
GRADE_AMBIGUOUS_SCORE = 0.15
GRADE_AMBIGUOUS_SUBJECT = 0.15
SUBGOAL_COVERAGE_THRESHOLD = 0.22

TOOL_TIMEOUT_SECONDS = {
    "hybrid_search": 6.0,
    "timeline_search": 3.0,
    "read_source": 3.0,
    "entity_graph": 4.0,
    "web_search": 6.0,
}

# Per-mode budgets — Fast never enters multi-round research.
MODE_BUDGETS: dict[str, dict[str, Any]] = {
    "fast": {
        "max_research_rounds": 1,
        "max_tool_calls": 1,
        "max_repair_attempts": 0,
        "top_k": 5,
        "verify": "light",
        "allow_web_fallback": False,
        "allow_llm_rewrite": False,
    },
    "adaptive": {
        "max_research_rounds": 2,
        "max_tool_calls": 4,
        "max_repair_attempts": 2,
        "top_k": 8,
        "verify": "full",
        "allow_web_fallback": False,  # still gated by ENABLE_WEB_SEARCH_FALLBACK
        "allow_llm_rewrite": False,
    },
    "deep": {
        "max_research_rounds": 2,
        "max_tool_calls": 4,
        "max_repair_attempts": 1,
        "top_k": 8,
        "verify": "full",
        "allow_web_fallback": True,
        "allow_llm_rewrite": True,
    },
}


def normalize_execution_mode(mode: str | None) -> ExecutionMode:
    """Map legacy classifier labels onto frozen Fast / Adaptive / Deep."""
    m = (mode or "adaptive").strip().lower()
    if m in {"fast", "fast_rag", "factual"}:
        return "fast"
    if m in {"deep", "deep_research"}:
        return "deep"
    if m in {"adaptive", "agentic", "graph"}:
        return "adaptive"
    return "adaptive"


def get_mode_budget(mode: str | None) -> dict[str, Any]:
    key = normalize_execution_mode(mode)
    return dict(MODE_BUDGETS[key])
