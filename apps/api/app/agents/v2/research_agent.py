"""Research policy: subgoal gaps + CRAG-lite grade + per-mode budgets + optional web/LLM."""

from __future__ import annotations

import uuid
from typing import Any

from app.agents.v2.budgets import get_mode_budget, normalize_execution_mode
from app.agents.v2.evidence_grade import rule_rewrite_query
from app.agents.v2.subgoals import decompose_subgoals
from app.core.config import settings


_TIMELINE_MARKERS = ("diễn biến", "niên biểu", "trình tự", "mốc thời gian", "quá trình", "tiến trình")


def _is_timeline_query(query: str) -> bool:
    return any(marker in query.casefold() for marker in _TIMELINE_MARKERS)


def plan_research(state: dict[str, Any]) -> dict[str, Any]:
    mode = normalize_execution_mode(
        str(state.get("execution_mode") or state.get("executed_mode") or "adaptive")
    )
    budget = get_mode_budget(mode)
    max_rounds = int(budget.get("max_research_rounds") or 2)
    max_tools = int(budget.get("max_tool_calls") or 3)

    query = str(state.get("active_query") or state.get("original_query") or "").strip()
    original = str(state.get("original_query") or query)
    questions = list(state.get("research_questions") or [])
    if not questions:
        questions = decompose_subgoals(original)

    gaps = list(state.get("information_gaps") or [])
    if not gaps and not state.get("evidence_ledger"):
        gaps = list(questions)

    covered = list(state.get("covered_questions") or [])
    if state.get("evidence_ledger") and not gaps and state.get("evidence_sufficient"):
        gaps = [q for q in questions if q not in covered]

    grade = state.get("evidence_grade") or (
        "Incorrect" if not state.get("evidence_ledger") else "Ambiguous"
    )
    tool_count = int(state.get("tool_call_count") or 0)
    research_round = int(state.get("research_round") or 0)
    budget_exhausted = research_round >= max_rounds or tool_count >= max_tools
    corrective_used = bool(state.get("corrective_hop_used"))
    web_used = bool(state.get("web_fallback_used"))
    allow_web = bool(budget.get("allow_web_fallback")) and settings.ENABLE_WEB_SEARCH_FALLBACK

    if (
        state.get("evidence_ledger")
        and not gaps
        and grade == "Correct"
        and not state.get("evidence_conflicts")
    ):
        return {
            "next_action": "compose",
            "evidence_sufficient": True,
            "information_gaps": [],
            "research_questions": questions,
            "evidence_grade": grade,
        }

    if budget_exhausted:
        can_publish_partial = bool(state.get("evidence_ledger")) and grade in {
            "Correct",
            "Ambiguous",
        }
        return {
            "next_action": "compose" if can_publish_partial else "abstain",
            "evidence_sufficient": False,
            "partial_evidence": can_publish_partial,
            "termination_reason": "research_budget_exhausted",
            "information_gaps": gaps,
            "research_questions": questions,
            "evidence_grade": grade,
        }

    # Web fallback: only after internal retrieve + Incorrect + flag + not used
    if (
        grade == "Incorrect"
        and state.get("evidence_ledger")
        and allow_web
        and not web_used
        and research_round >= 1
    ):
        return {
            "research_questions": questions,
            "information_gaps": gaps,
            "web_fallback_used": True,
            "pending_tool_calls": [
                {
                    "call_id": str(uuid.uuid4()),
                    "tool_name": "web_search",
                    "arguments": {
                        "query": original,
                        "max_results": settings.WEB_SEARCH_MAX_RESULTS,
                    },
                }
            ],
            "next_action": "call_tools",
            "evidence_sufficient": False,
            "evidence_grade": grade,
        }

    if grade == "Incorrect" and state.get("evidence_ledger") and research_round >= 1:
        if corrective_used or web_used or research_round >= max_rounds:
            return {
                "next_action": "abstain",
                "evidence_sufficient": False,
                "termination_reason": "evidence_grade_incorrect",
                "research_questions": questions,
                "evidence_grade": grade,
            }

    # Corrective hop for Ambiguous / Incorrect
    if grade in {"Ambiguous", "Incorrect"} and state.get("evidence_ledger") and not corrective_used:
        target = original if _is_timeline_query(original) else (gaps[0] if gaps else original)
        # Prefer rule rewrite; LLM rewrite is applied asynchronously by workflow if flagged
        rewritten = rule_rewrite_query(original, target)
        pending = {
            "call_id": str(uuid.uuid4()),
            "tool_name": "hybrid_search",
            "arguments": {
                "query": rewritten,
                "filters": state.get("filters"),
                "top_k": budget.get("top_k"),
            },
        }
        # Hint for optional LLM rewrite (workflow may upgrade query)
        return {
            "research_questions": questions,
            "information_gaps": gaps,
            "active_query": rewritten,
            "corrective_hop_used": True,
            "pending_llm_rewrite": bool(
                settings.ENABLE_LLM_QUERY_REWRITE and mode != "fast" and not _is_timeline_query(original)
            ),
            "rewrite_seed": target,
            "pending_tool_calls": [pending],
            "next_action": "call_tools",
            "evidence_sufficient": False,
            "evidence_grade": grade,
        }

    if gaps or not state.get("evidence_ledger"):
        target = original if _is_timeline_query(original) else (gaps[0] if gaps else original)
        return {
            "research_questions": questions,
            "information_gaps": gaps,
            "pending_tool_calls": [
                {
                    "call_id": str(uuid.uuid4()),
                    "tool_name": "hybrid_search",
                    "arguments": {
                        "query": target,
                        "filters": state.get("filters"),
                        "top_k": budget.get("top_k"),
                    },
                }
            ],
            "next_action": "call_tools",
            "evidence_sufficient": False,
            "evidence_grade": grade,
        }

    return {
        "next_action": (
            "compose"
            if state.get("evidence_ledger") and grade in {"Correct", "Ambiguous"}
            else "abstain"
        ),
        "evidence_sufficient": False,
        "partial_evidence": bool(state.get("evidence_ledger")) and bool(gaps),
        "research_questions": questions,
        "information_gaps": gaps,
        "evidence_grade": grade,
    }
