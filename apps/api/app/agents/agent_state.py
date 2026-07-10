from typing import TypedDict, Any

class AgentState(TypedDict, total=False):
    # Core inputs
    query: str  # V1 compatibility
    original_query: str
    active_query: str
    session_id: str | None
    filters: dict | None
    
    # Budgets & Controls
    execution_mode: str  # "fast", "adaptive", "deep"
    budget_rounds: int   # max search rounds allowed
    budget_tools: int    # max tool calls allowed
    
    # State tracking
    current_round: int
    tool_calls_count: int
    repair_attempts: int
    current_step: int  # V1 compatibility
    
    # Working memory
    ledger: list[str]  # Agent thinking process history
    agent_trace: list[dict[str, Any]]  # V1 compatibility
    subquestions: list[Any]  # Can be list[str] or list[dict[str, Any]]
    retrieved_chunks: list[dict[str, Any]]
    timeline_events: list[dict[str, Any]]
    graph_entities: list[dict[str, Any]]
    evidence: list[dict[str, Any]]
    
    # Selection queries (V1/V2 routing helper)
    retrieval_queries: list[str]
    timeline_queries: list[str]
    graph_slugs: list[str]
    selected_tools: list[str]
    
    # Synthesis, verification & output
    answer: str | None
    draft_answer: str | None  # V1 compatibility
    citations: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    unsupported_claims: list[Any]
    claim_support_rate: float
    
    # V1 Results compatibility
    verification_result: dict[str, Any] | None
    critic_result: dict[str, Any] | None
    final_quality_gate: dict[str, Any] | None
    planner_result: dict[str, Any] | None
    web_search_performed: bool
    extractive_fallback: bool

    # V1 Compatibility fields
    retry_count: int
    confidence: float
    intent: str
    plan: list[dict[str, Any]] | list[str]
    retrieved_docs: list[dict[str, Any]]
    reasoning_trace: list[str]
    errors: list[str]
    final_answer: str

