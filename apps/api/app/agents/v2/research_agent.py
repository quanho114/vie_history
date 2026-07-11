"""Single research planner and deterministic sufficiency guard."""

from __future__ import annotations

import uuid
from typing import Any

from app.agents.v2.budgets import MAX_RESEARCH_ROUNDS, MAX_TOTAL_TOOL_CALLS


def plan_research(state: dict[str, Any]) -> dict[str, Any]:
    query = str(state.get("active_query") or state.get("original_query") or "").strip()
    questions = list(state.get("research_questions") or [query])
    gaps = [question for question in questions if question not in state.get("covered_questions", [])]
    budget_exhausted = (
        int(state.get("research_round", 0)) >= MAX_RESEARCH_ROUNDS
        or int(state.get("tool_call_count", 0)) >= MAX_TOTAL_TOOL_CALLS
    )
    if state.get("evidence_ledger") and not gaps and not state.get("evidence_conflicts"):
        return {"next_action": "compose", "evidence_sufficient": True, "information_gaps": []}
    if budget_exhausted:
        return {
            "next_action": "compose" if state.get("evidence_ledger") else "abstain",
            "evidence_sufficient": False,
            "termination_reason": "research_budget_exhausted",
            "information_gaps": gaps,
        }
    target = gaps[0] if gaps else query
    return {
        "research_questions": questions,
        "information_gaps": gaps,
        "pending_tool_calls": [
            {
                "call_id": str(uuid.uuid4()),
                "tool_name": "hybrid_search",
                "arguments": {"query": target, "filters": state.get("filters")},
            }
        ],
        "next_action": "call_tools",
        "evidence_sufficient": False,
    }
