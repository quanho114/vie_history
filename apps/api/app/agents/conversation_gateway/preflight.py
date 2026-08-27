"""Unified preflight routing before ReAct retrieval."""

from __future__ import annotations

from typing import Any

from app.agents.conversation_gateway.ambiguity_gate import (
    PreflightDecision,
    QueryUnderstanding,
    assess_query_ambiguity,
)
from app.agents.conversation_gateway.freshness_gate import assess_freshness


def _requested_scope(task_type: str) -> str:
    if task_type == "comparison":
        return "comparison"
    if task_type in {"synthesis", "timeline", "summarize"}:
        return "overview"
    if task_type in {"factoid", "definition", "causal", "consequence"}:
        return "single"
    return "unknown"


def understand_query(query: str) -> QueryUnderstanding:
    """Build a validated semantic frame from existing gateway signals."""
    from app.agents.conversation_gateway.rules import classify_rules

    classification = classify_rules(query)
    task_type = classification.task_type if classification is not None else "other"
    freshness = assess_freshness(query)
    return QueryUnderstanding(
        intent_family=classification.intent_family if classification is not None else "unknown",
        task_type=task_type,
        requested_scope=_requested_scope(task_type),
        freshness=freshness.kind,
        referenced_entities=tuple(classification.referenced_entities) if classification is not None else (),
        constraints={"freshness_reason": freshness.reason},
    )


def _resolve_selected_candidate(routing_context: dict[str, Any] | None) -> tuple[str, str] | None:
    if not routing_context:
        return None

    family_id = str(routing_context.get("family_id") or "")
    candidate_id = str(routing_context.get("candidate_id") or "")
    if not family_id or not candidate_id:
        return None

    from app.agents.conversation_gateway.ambiguity_gate import _load_families

    for family in _load_families():
        if family.id != family_id:
            continue
        if candidate_id == "all" or any(candidate.id == candidate_id for candidate in family.candidates):
            return family.label, candidate_id
    return None


async def assess_preflight(
    query: str,
    task_type: str | None = None,
    *,
    routing_context: dict[str, Any] | None = None,
    embedder: Any | None = None,
) -> PreflightDecision:
    """Apply freshness policy before semantic ambiguity resolution."""
    understanding = understand_query(query)
    effective_task_type = task_type or understanding.task_type
    freshness = assess_freshness(query)
    if freshness.requires_web:
        return PreflightDecision(
            action="web_required",
            reason=freshness.reason,
            web_query=freshness.web_query or query.strip(),
            trace={
                "freshness": freshness.kind,
                "requested_scope": understanding.requested_scope,
            },
        )

    if routing_context is not None:
        selected = _resolve_selected_candidate(routing_context)
        if selected is None:
            return PreflightDecision(
                action="refuse",
                reason="invalid_routing_context",
                trace={"freshness": freshness.kind},
            )
        family_label, candidate_id = selected
        if candidate_id == "all":
            return PreflightDecision(
                action="answer_all",
                reason="selected_all_candidates",
                enriched_query=(
                    f"{query}\n\nResolved family: {family_label}. "
                    "Cover all materially different interpretations and keep their evidence separate."
                ),
                trace={
                    "freshness": freshness.kind,
                    "requested_scope": "overview",
                    "selected_candidate_id": "all",
                },
            )
        return PreflightDecision(
            action="proceed",
            reason="selected_candidate",
            enriched_query=(
                f"{query}\n\nResolved candidate: {family_label} / {candidate_id}. "
                "Use this candidate only and do not switch to another interpretation."
            ),
            trace={
                "freshness": freshness.kind,
                "requested_scope": understanding.requested_scope,
                "selected_candidate_id": candidate_id,
            },
        )

    decision = await assess_query_ambiguity(query, effective_task_type, embedder=embedder)
    return PreflightDecision(
        action=decision.action,
        reason=decision.reason,
        question=decision.question,
        options=decision.options,
        enriched_query=decision.enriched_query,
        web_query=decision.web_query,
        trace={
            **decision.trace,
            "freshness": freshness.kind,
            "requested_scope": understanding.requested_scope,
        },
    )
