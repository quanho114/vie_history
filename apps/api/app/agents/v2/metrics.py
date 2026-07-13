"""Structured execution metrics for V2 agent runs (baseline / regression)."""

from __future__ import annotations

from typing import Any


def build_run_metrics(state: dict[str, Any]) -> dict[str, Any]:
    """Extract compact metrics from final agent state for traces and eval harness."""
    verification = dict(state.get("verification_result") or {})
    gate = dict(state.get("final_quality_gate") or {})
    tool_history = list(state.get("tool_call_history") or state.get("tool_results") or [])
    actual_tools = sorted({str(call.get("tool_name") or "") for call in tool_history if call.get("tool_name")})
    return {
        "execution_mode": state.get("execution_mode") or state.get("executed_mode"),
        "requested_mode": state.get("requested_mode"),
        "executed_mode": state.get("executed_mode"),
        "research_round": int(state.get("research_round") or 0),
        "tool_call_count": int(state.get("tool_call_count") or 0),
        "repair_attempts": int(state.get("repair_attempts") or 0),
        "evidence_count": len(state.get("evidence_ledger") or state.get("retrieved_chunks") or []),
        "evidence_grade": state.get("evidence_grade"),
        "subgoal_count": len(state.get("research_questions") or []),
        "covered_subgoals": len(state.get("covered_questions") or []),
        "information_gaps": len(state.get("information_gaps") or []),
        "citation_coverage": verification.get("citation_coverage"),
        "weighted_claim_support": verification.get("weighted_claim_support"),
        "unsupported_critical_count": verification.get("unsupported_critical_count"),
        "contradiction_count": verification.get("contradiction_count"),
        "gate_pass": bool(gate.get("pass")),
        "termination_reason": state.get("termination_reason") or gate.get("termination_reason"),
        "llm_compose_calls": int(state.get("llm_compose_calls") or 0),
        "llm_repair_calls": int(state.get("llm_repair_calls") or 0),
        "actual_tools": actual_tools,
        "tool_calls": [
            {
                "tool_name": call.get("tool_name"),
                "status": call.get("status"),
                "error_code": call.get("error_code"),
                "duration_ms": call.get("duration_ms"),
            }
            for call in tool_history
        ],
        "evidence_snapshots": list(state.get("evidence_snapshots") or []),
        "repair_history": list(state.get("repair_history") or []),
    }
