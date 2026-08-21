"""Clean state schema for the V2 adaptive workflow."""

from __future__ import annotations

from typing import Any, Literal, TypedDict


class ToolCall(TypedDict):
    call_id: str
    tool_name: str
    arguments: dict[str, Any]


class ToolResult(TypedDict):
    call_id: str
    tool_name: str
    status: Literal["success", "timeout", "error", "empty"]
    data: list[dict[str, Any]]
    duration_ms: int
    error_code: str | None


class EvidenceItem(TypedDict):
    evidence_id: str
    citation_key: str
    document_id: str
    chunk_id: str
    revision_id: str | None
    source_version: str | None
    ingested_at: str | None
    content_hash: str
    content: str
    source_url: str | None
    section_path: list[str]
    span_start: int | None
    span_end: int | None
    retrieval_score: float | None
    rerank_score: float | None
    source_type: str


class AtomicClaim(TypedDict):
    claim_id: str
    text: str
    claim_type: str
    importance: Literal["critical", "supporting", "contextual"]
    section_id: str | None
    citation_keys: list[str]
    status: Literal["supported", "partially_supported", "unsupported", "contradicted"]
    verification_score: float
    matched_evidence_ids: list[str]
    error_reason: str | None
    issue_type: str | None
    suggested_action: str | None


class AnswerSection(TypedDict):
    section_id: str
    title: str | None
    text: str
    purpose: Literal["direct_answer", "explanation", "context", "timeline", "comparison", "conclusion"]
    citation_keys: list[str]


class VerificationResult(TypedDict):
    citation_validity: bool
    provenance_validity: bool
    citation_coverage: float
    weighted_claim_support: float
    unsupported_critical_count: int
    contradiction_count: int


class RepairPlan(TypedDict, total=False):
    claim_ids: list[str]
    action: Literal["retrieve_more", "remove_claim", "rewrite_with_existing_evidence", "abstain"]
    search_queries: list[str]
    affected_sections: list[str]
    should_retrieve: bool


class V2AgentState(TypedDict, total=False):
    original_query: str
    active_query: str
    execution_mode: Literal["fast", "adaptive", "deep"]
    requested_mode: str | None
    executed_mode: str | None
    filters: dict[str, Any] | None
    session_id: str | None
    research_round: int
    tool_call_count: int
    repair_attempts: int
    next_action: Literal["call_tools", "compose", "abstain"] | None
    research_questions: list[str]
    covered_questions: list[str]
    information_gaps: list[str]
    subgoal_coverage: dict[str, float]
    evidence_grade: Literal["Correct", "Ambiguous", "Incorrect"] | None
    evidence_grade_detail: dict[str, Any]
    corrective_hop_used: bool
    claim_oriented_hop_used: bool
    pending_tool_calls: list[ToolCall]
    tool_results: list[ToolResult]
    tool_call_history: list[ToolResult]
    evidence_snapshots: list[dict[str, Any]]
    repair_history: list[dict[str, Any]]
    evidence_ledger: list[EvidenceItem]
    evidence_conflicts: list[dict[str, Any]]
    evidence_sufficient: bool
    draft_answer: str | None
    answer_sections: list[AnswerSection]
    claims: list[AtomicClaim]
    unsupported_claims: list[AtomicClaim]
    verification_result: VerificationResult | None
    repair_plan: RepairPlan | None
    final_answer: str | None
    termination_reason: str | None
    trace: list[dict[str, Any]]
    llm_compose_calls: int
    llm_repair_calls: int
    run_metrics: dict[str, Any]
