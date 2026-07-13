from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field

WorkflowId = Literal[
    "direct_response",
    "scope_response",
    "safe_refusal",
    "ask_clarification",
    "transform_previous_answer",
    "reverify_previous_answer",
    "contextual_answer",
    "history_pipeline",
]


class ChatClassification(BaseModel):
    intent_family: Literal[
        "social",
        "system_help",
        "history_query",
        "source_query",
        "follow_up",
        "answer_transform",
        "correction",
        "feedback",
        "out_of_scope",
        "unsafe",
        "unclear",
    ]
    task_type: Literal[
        "greeting",
        "chitchat",
        "thanks",
        "acknowledgement",
        "stop",
        "capability",
        "usage_help",
        "factoid",
        "definition",
        "timeline",
        "causal",
        "consequence",
        "comparison",
        "synthesis",
        "multi_hop",
        "source_lookup",
        "citation_explanation",
        "summarize",
        "expand",
        "simplify",
        "reformat",
        "verify_again",
        "correct_false_premise",
        "other",
    ]
    context_relation: Literal[
        "standalone",
        "follow_up",
        "refers_previous_answer",
        "refers_previous_source",
        "refers_attachment",
        "topic_switch",
    ]
    response_depth: Literal["concise", "standard", "detailed"] = "standard"
    requested_format: Literal["auto", "prose", "bullets", "table", "timeline"] = "auto"
    resolved_query: str | None = None
    referenced_entities: list[str] = Field(default_factory=list)
    answer_policy: Literal[
        "direct_response",
        "fast_grounded",
        "adaptive_research",
        "reuse_previous_evidence",
        "transform_previous_answer",
        "ask_clarification",
        "safe_refusal",
        "abstain",
    ]
    confidence: float
    reason_code: str
    source: Literal["rule", "llm", "fallback"] = "rule"


@dataclass
class SessionContext:
    last_user_queries: list[str] = field(default_factory=list)
    last_assistant_answer: str | None = None
    last_assistant_summary: str | None = None
    last_citations: list[dict[str, Any]] = field(default_factory=list)
    last_evidence_refs: list[dict[str, Any]] = field(default_factory=list)
    last_entities: list[str] = field(default_factory=list)
    active_topic: str | None = None
    has_previous_answer: bool = False
    has_previous_evidence: bool = False
    last_classification: dict[str, Any] | None = None
    # Chat attachment context (from request filters)
    attached_document_id: str | None = None
    attached_document_title: str | None = None
    has_attachment: bool = False
