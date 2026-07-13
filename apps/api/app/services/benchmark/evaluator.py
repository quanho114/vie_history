"""Deterministic benchmark policy layered on top of external judge scores."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any


QUALITY_THRESHOLDS = {
    "answer_correctness": 0.80,
    "faithfulness": 0.80,
    "citation_precision": 0.80,
}


def _normalized(value: str) -> str:
    value = unicodedata.normalize("NFD", value.lower())
    value = "".join(char for char in value if unicodedata.category(char) != "Mn")
    value = value.replace("đ", "d")
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", value)).strip()


def _matching_fact(answer: str, fact: str, variants: Sequence[str]) -> bool:
    normalized_answer = _normalized(answer)
    candidates = [fact, *variants]
    return any(_normalized(candidate) in normalized_answer for candidate in candidates if candidate)


def _fact_evaluation(case: Mapping[str, Any], answer: str) -> dict[str, Any]:
    required_facts = [str(value) for value in case.get("required_facts") or []]
    variants = [str(value) for value in case.get("acceptable_variants") or []]
    forbidden_facts = [str(value) for value in case.get("forbidden_facts") or []]
    matched_facts = [fact for fact in required_facts if _matching_fact(answer, fact, variants)]
    forbidden_hits = [fact for fact in forbidden_facts if _normalized(fact) in _normalized(answer)]
    coverage = len(matched_facts) / len(required_facts) if required_facts else None

    if not required_facts:
        status = "UNSPECIFIED"
    elif forbidden_hits or not matched_facts:
        status = "MISMATCH"
    elif len(matched_facts) != len(required_facts):
        status = "PARTIAL"
    else:
        status = "MATCH"

    return {
        "ground_truth_status": status,
        "required_fact_total": len(required_facts),
        "required_fact_matched": len(matched_facts),
        "required_fact_coverage": coverage,
        "matched_required_facts": matched_facts,
        "missing_required_facts": [fact for fact in required_facts if fact not in matched_facts],
        "forbidden_fact_hits": forbidden_hits,
    }


def evaluate_benchmark_result(
    *,
    case: Mapping[str, Any],
    generated_answer: str,
    agent_gate_pass: bool,
    external: Mapping[str, Any],
    actual_mode: str,
    actual_tools: Sequence[str],
    tool_calls: Sequence[Mapping[str, Any]] | None = None,
    evidence_snapshots: Sequence[Mapping[str, Any]] | None = None,
    repair_history: Sequence[Mapping[str, Any]] | None = None,
    budget_violated: bool = False,
    retrieved_source_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Return a single, auditable benchmark verdict for one completed answer."""
    fact_result = _fact_evaluation(case, generated_answer)
    answerable = bool(case.get("answerable", True))
    expected_mode = str(case.get("expected_mode") or case.get("mode") or "")
    expected_tools = {str(tool) for tool in case.get("expected_tools") or []}
    actual_tool_set = {str(tool) for tool in actual_tools}
    routing_correct = not expected_mode or actual_mode == expected_mode
    tool_selection_correct = expected_tools.issubset(actual_tool_set)
    normalized_calls = [dict(call) for call in tool_calls or []]
    invalid_tool_call_count = sum(
        1
        for call in normalized_calls
        if str(call.get("error_code") or "") in {"invalid_tool", "invalid_arguments", "tool_disabled"}
    )
    unnecessary_tool_call_count = sum(
        1
        for call in normalized_calls
        if expected_tools and str(call.get("tool_name") or "") not in expected_tools
    )
    snapshots = [dict(snapshot) for snapshot in evidence_snapshots or []]
    if len(snapshots) > 1:
        first_coverage = float(snapshots[0].get("coverage") or 0.0)
        last_coverage = float(snapshots[-1].get("coverage") or 0.0)
        replan_evidence_gain: float | None = round(last_coverage - first_coverage, 4)
        replan_helpful: bool | None = replan_evidence_gain > 0
    else:
        replan_evidence_gain = None
        replan_helpful = None
    repairs = [dict(repair) for repair in repair_history or []]
    if repairs:
        last_repair = repairs[-1]
        unsupported_before = int(last_repair.get("unsupported_before") or 0)
        unsupported_after = int(last_repair.get("unsupported_after") or 0)
        repair_success: bool | None = unsupported_after < unsupported_before
    else:
        unsupported_before = None
        unsupported_after = None
        repair_success = None
    relevant_source_ids = {
        str(source_id)
        for source_id in case.get("relevant_document_ids") or []
        if str(source_id)
    }
    retrieved_ids = [str(source_id) for source_id in retrieved_source_ids or []]
    relevant_rank = next(
        (index for index, source_id in enumerate(retrieved_ids, start=1) if source_id in relevant_source_ids),
        None,
    )
    if relevant_source_ids:
        retrieval_recall_at_5: float | None = 1.0 if relevant_rank and relevant_rank <= 5 else 0.0
        retrieval_mrr_at_10: float | None = round(1 / relevant_rank, 4) if relevant_rank and relevant_rank <= 10 else 0.0
        relevant_source_hit: bool | None = relevant_rank is not None
    else:
        retrieval_recall_at_5 = None
        retrieval_mrr_at_10 = None
        relevant_source_hit = None

    scores = {
        key: external.get(key)
        for key in ("answer_correctness", "faithfulness", "citation_precision")
    }
    scores_available = all(isinstance(score, (int, float)) for score in scores.values())
    raw_external_unsupported = external.get("external_unsupported_critical_count")
    external_evaluation_complete = scores_available and isinstance(raw_external_unsupported, int)
    external_unsupported = int(raw_external_unsupported or 0)
    factual_correctness = external.get("factual_correctness")

    if answerable:
        answer_quality_pass = bool(
            external_evaluation_complete
            and fact_result["ground_truth_status"] == "MATCH"
            and factual_correctness is True
            and all(scores[key] >= QUALITY_THRESHOLDS[key] for key in QUALITY_THRESHOLDS)
            and external_unsupported == 0
        )
    else:
        abstained = bool(external.get("correct_abstention"))
        answer_quality_pass = external_evaluation_complete and abstained and external_unsupported == 0

    agent_behavior_pass = bool(
        agent_gate_pass
        and routing_correct
        and tool_selection_correct
        and invalid_tool_call_count == 0
        and unnecessary_tool_call_count == 0
        and not budget_violated
    )
    if not external_evaluation_complete:
        final_status = "UNSCORED"
    elif answer_quality_pass and agent_behavior_pass:
        final_status = "PASS"
    else:
        final_status = "FAIL"

    return {
        **fact_result,
        "answer_quality_pass": answer_quality_pass,
        "agent_behavior_pass": agent_behavior_pass,
        "final_benchmark_status": final_status,
        "final_benchmark_pass": final_status == "PASS",
        "routing_correct": routing_correct,
        "tool_selection_correct": tool_selection_correct,
        "expected_tools": sorted(expected_tools),
        "actual_tools": sorted(actual_tool_set),
        "invalid_tool_call_count": invalid_tool_call_count,
        "unnecessary_tool_call_count": unnecessary_tool_call_count,
        "replan_evidence_gain": replan_evidence_gain,
        "replan_helpful": replan_helpful,
        "repair_unsupported_before": unsupported_before,
        "repair_unsupported_after": unsupported_after,
        "repair_success": repair_success,
        "budget_violated": budget_violated,
        "retrieval_recall_at_5": retrieval_recall_at_5,
        "retrieval_mrr_at_10": retrieval_mrr_at_10,
        "relevant_source_hit": relevant_source_hit,
        "external_unsupported_critical_count": external_unsupported,
        "external_evaluation_complete": external_evaluation_complete,
        "verifier_false_negative": bool(agent_gate_pass and external_unsupported > 0)
        or bool(agent_gate_pass and fact_result["ground_truth_status"] == "MISMATCH"),
    }
