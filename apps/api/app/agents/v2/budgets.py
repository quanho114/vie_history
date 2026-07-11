"""Hard execution and publication budgets for V2."""

MAX_RESEARCH_ROUNDS = 2
MAX_TOTAL_TOOL_CALLS = 4
MAX_REPAIR_ATTEMPTS = 1

MAX_EVIDENCE_ITEMS = 12
MAX_EVIDENCE_TOKENS = 8000
MAX_TRACE_EVENTS = 50

MIN_CITATION_COVERAGE = 0.90
MIN_WEIGHTED_SUPPORT = 0.85

TOOL_TIMEOUT_SECONDS = {
    "hybrid_search": 4.0,
    "timeline_search": 3.0,
    "read_source": 3.0,
    "entity_graph": 4.0,
    "web_search": 6.0,
}
