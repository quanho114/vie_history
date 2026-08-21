"""Structured execution metrics for V2 agent runs (baseline / regression / thesis).

Two layers:
  - build_run_metrics: full trace snapshot used by orchestrator / UI
  - compute_agentic_metrics: compact behavior KPIs for Chapter-5 tables
"""

from __future__ import annotations

from typing import Any


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _repair_entries(state: dict[str, Any]) -> list[dict[str, Any]]:
    history = list(state.get("repair_history") or [])
    return [dict(item) for item in history if isinstance(item, dict)]


def _is_retrieve_repair(entry: dict[str, Any]) -> bool:
    """True when a repair step actually tried to fetch more evidence."""
    action = str(entry.get("action") or "").strip().lower()
    if action in {"retrieve_more", "hybrid_search", "search"}:
        return True
    if entry.get("should_retrieve") is True:
        return True
    if entry.get("retrieve_queries"):
        return True
    if _as_int(entry.get("retrieve_result_count"), 0) > 0:
        return True
    return False


def compute_agentic_metrics(run_state: dict[str, Any]) -> dict[str, Any]:
    """Compute compact agentic behavior KPIs after each run.

    Designed for Before/After thesis tables (research rounds, repair policy,
    gate pass, critical unsupported, tool orchestration).
    """
    state = dict(run_state or {})
    verification = dict(state.get("verification_result") or {})
    gate = dict(state.get("final_quality_gate") or {})
    repairs = _repair_entries(state)

    research_rounds = _as_int(
        state.get("research_round")
        if state.get("research_round") is not None
        else state.get("research_rounds"),
        0,
    )
    repair_attempts = _as_int(state.get("repair_attempts"), 0)
    repair_total = len(repairs) if repairs else repair_attempts
    retrieve_more_count = sum(1 for item in repairs if _is_retrieve_repair(item))
    rewrite_count = sum(
        1
        for item in repairs
        if str(item.get("action") or "") == "rewrite_with_existing_evidence"
    )

    critical_unsupported = _as_int(
        verification.get("unsupported_critical_count")
        if verification.get("unsupported_critical_count") is not None
        else gate.get("critical_unsupported_count"),
        0,
    )
    citation_coverage = _as_float(verification.get("citation_coverage"))
    weighted_support = _as_float(verification.get("weighted_claim_support"))

    gate_pass = bool(gate.get("pass"))
    termination = str(
        state.get("termination_reason") or gate.get("termination_reason") or ""
    )
    tool_calls = _as_int(state.get("tool_call_count"), 0)
    mode = str(
        state.get("execution_mode")
        or state.get("executed_mode")
        or state.get("mode")
        or "unknown"
    )

    return {
        # Core agentic KPIs (Chapter 5)
        "research_rounds": research_rounds,
        "repair_total": repair_total,
        "repair_retrieve_count": retrieve_more_count,
        "repair_rewrite_count": rewrite_count,
        "repair_retrieve_rate": (
            round(retrieve_more_count / repair_total, 4) if repair_total > 0 else 0.0
        ),
        "final_gate_pass": gate_pass,
        "critical_unsupported_final": critical_unsupported,
        "tool_calls_per_query": tool_calls,
        "mode": mode,
        # Supporting quality signals
        "citation_coverage": citation_coverage,
        "weighted_claim_support": weighted_support,
        "llm_compose_calls": _as_int(state.get("llm_compose_calls"), 0),
        "llm_repair_calls": _as_int(state.get("llm_repair_calls"), 0),
        "subgoal_count": len(state.get("research_questions") or []),
        "covered_subgoals": len(state.get("covered_questions") or []),
        "abstained": "abstain" in termination.lower(),
        "termination_reason": termination or None,
        "evidence_grade": state.get("evidence_grade"),
        "evidence_count": len(
            state.get("evidence_ledger") or state.get("retrieved_chunks") or []
        ),
    }


def build_run_metrics(state: dict[str, Any]) -> dict[str, Any]:
    """Extract compact metrics from final agent state for traces and eval harness."""
    verification = dict(state.get("verification_result") or {})
    gate = dict(state.get("final_quality_gate") or {})
    tool_history = list(state.get("tool_call_history") or state.get("tool_results") or [])
    actual_tools = sorted(
        {
            str(call.get("tool_name") or "")
            for call in tool_history
            if isinstance(call, dict) and call.get("tool_name")
        }
    )
    agentic = compute_agentic_metrics(state)

    base = {
        "execution_mode": state.get("execution_mode") or state.get("executed_mode"),
        "requested_mode": state.get("requested_mode"),
        "executed_mode": state.get("executed_mode"),
        "research_round": agentic["research_rounds"],
        "tool_call_count": agentic["tool_calls_per_query"],
        "repair_attempts": _as_int(state.get("repair_attempts"), 0),
        "evidence_count": agentic["evidence_count"],
        "evidence_grade": state.get("evidence_grade"),
        "subgoal_count": agentic["subgoal_count"],
        "covered_subgoals": agentic["covered_subgoals"],
        "information_gaps": len(state.get("information_gaps") or []),
        "citation_coverage": verification.get("citation_coverage"),
        "weighted_claim_support": verification.get("weighted_claim_support"),
        "unsupported_critical_count": verification.get("unsupported_critical_count"),
        "contradiction_count": verification.get("contradiction_count"),
        "gate_pass": bool(gate.get("pass")),
        "termination_reason": state.get("termination_reason") or gate.get("termination_reason"),
        "llm_compose_calls": agentic["llm_compose_calls"],
        "llm_repair_calls": agentic["llm_repair_calls"],
        "actual_tools": actual_tools,
        "tool_calls": [
            {
                "tool_name": call.get("tool_name"),
                "status": call.get("status"),
                "error_code": call.get("error_code"),
                "duration_ms": call.get("duration_ms"),
            }
            for call in tool_history
            if isinstance(call, dict)
        ],
        "evidence_snapshots": list(state.get("evidence_snapshots") or []),
        "repair_history": list(state.get("repair_history") or []),
        # Nested agentic KPI block (explicit for report harness)
        "agentic": agentic,
        # Flat aliases (easy JSONPath / pandas)
        "research_rounds": agentic["research_rounds"],
        "repair_total": agentic["repair_total"],
        "repair_retrieve_count": agentic["repair_retrieve_count"],
        "repair_retrieve_rate": agentic["repair_retrieve_rate"],
        "final_gate_pass": agentic["final_gate_pass"],
        "critical_unsupported_final": agentic["critical_unsupported_final"],
        "tool_calls_per_query": agentic["tool_calls_per_query"],
    }
    return base
