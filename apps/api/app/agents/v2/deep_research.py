"""Experimental Deep mode: larger budgets + forced multi-subgoal coverage."""

from __future__ import annotations

from typing import Any

from app.agents.v2.subgoals import decompose_subgoals


def resolve_deep_mode(requested_mode: str, *, enabled: bool) -> dict[str, Any]:
    if requested_mode == "deep" and not enabled:
        return {
            "requested_mode": "deep",
            "executed_mode": "adaptive",
            "fallback_reason": "deep_research_disabled",
        }
    return {"requested_mode": requested_mode, "executed_mode": requested_mode, "fallback_reason": None}


def prepare_deep_state(query: str, state: dict[str, Any] | None = None) -> dict[str, Any]:
    """Enrich initial state for Deep: always multi-subgoal research questions."""
    base = dict(state or {})
    goals = decompose_subgoals(query)
    # Deep forces at least causal-style expansion when single factoid
    if len(goals) == 1:
        goals = [
            f"Bối cảnh: {query}",
            f"Diễn biến / sự kiện chính: {query}",
            f"Kết quả / ý nghĩa: {query}",
        ]
    base["research_questions"] = goals
    base["information_gaps"] = list(goals)
    base["covered_questions"] = []
    base["execution_mode"] = "deep"
    base["executed_mode"] = "deep"
    return base
