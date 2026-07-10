from typing import TypedDict, Annotated, Sequence, Any
import operator

class AgentState(TypedDict):
    # Core inputs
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
    
    # Working memory
    ledger: list[str]  # Agent thinking process history
    subquestions: list[dict[str, Any]]  # For deep mode sub-tasks
    retrieved_chunks: list[dict[str, Any]]
    
    # Synthesis, verification & output
    answer: str | None
    citations: list[dict[str, Any]]
    claims: list[dict[str, Any]]
    unsupported_claims: list[dict[str, Any]]
    claim_support_rate: float
