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
    importance: Literal["critical", "supporting"]
    citation_keys: list[str]
    status: Literal["supported", "partially_supported", "unsupported", "contradicted"]
    verification_score: float
    matched_evidence_ids: list[str]
    error_reason: str | None


class VerificationResult(TypedDict):
    citation_validity: bool
    provenance_validity: bool
    citation_coverage: float
    weighted_claim_support: float
    unsupported_critical_count: int
    contradiction_count: int


class RepairPlan(TypedDict):
    claim_ids: list[str]
    action: Literal["retrieve_more", "remove_claim", "rewrite_with_existing_evidence", "abstain"]
    search_queries: list[str]
    affected_sections: list[str]


class V2AgentState(TypedDict, total=False):
    original_query: str
    active_query: str
    execution_mode: Literal["adaptive", "deep"]
    filters: dict[str, Any] | None
    session_id: str | None
    research_round: int
    tool_call_count: int
    repair_attempts: int
    next_action: Literal["call_tools", "compose", "abstain"] | None
    research_questions: list[str]
    covered_questions: list[str]
    information_gaps: list[str]
    pending_tool_calls: list[ToolCall]
    tool_results: list[ToolResult]
    evidence_ledger: list[EvidenceItem]
    evidence_conflicts: list[dict[str, Any]]
    evidence_sufficient: bool
    draft_answer: str | None
    claims: list[AtomicClaim]
    unsupported_claims: list[AtomicClaim]
    verification_result: VerificationResult | None
    repair_plan: RepairPlan | None
    final_answer: str | None
    termination_reason: str | None
    trace: list[dict[str, Any]]
