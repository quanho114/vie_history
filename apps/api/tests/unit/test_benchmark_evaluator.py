from app.services.benchmark.evaluator import evaluate_benchmark_result
from app.services.benchmark.task import build_evaluation_contexts


def _case(**overrides):
    case = {
        "required_facts": ["60 ngày"],
        "acceptable_variants": ["trong vòng 60 ngày"],
        "forbidden_facts": ["90 ngày"],
        "answerable": True,
        "expected_mode": "fast",
        "expected_tools": ["hybrid_search"],
    }
    case.update(overrides)
    return case


def _external(**overrides):
    evaluation = {
        "factual_correctness": True,
        "faithfulness": 0.95,
        "answer_correctness": 0.92,
        "citation_precision": 0.90,
        "external_unsupported_critical_count": 0,
    }
    evaluation.update(overrides)
    return evaluation


def test_internal_gate_cannot_override_missing_required_fact() -> None:
    result = evaluate_benchmark_result(
        case=_case(),
        generated_answer="Mỹ rút quân theo lộ trình đã thỏa thuận.",
        agent_gate_pass=True,
        external=_external(factual_correctness=False, answer_correctness=0.0),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["ground_truth_status"] == "MISMATCH"
    assert result["final_benchmark_status"] == "FAIL"
    assert result["final_benchmark_pass"] is False
    assert result["verifier_false_negative"] is True


def test_complete_grounded_agentic_result_passes() -> None:
    result = evaluate_benchmark_result(
        case=_case(),
        generated_answer="Theo Hiệp định Paris, Mỹ phải rút quân trong vòng 60 ngày.",
        agent_gate_pass=True,
        external=_external(),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["ground_truth_status"] == "MATCH"
    assert result["routing_correct"] is True
    assert result["tool_selection_correct"] is True
    assert result["answer_quality_pass"] is True
    assert result["agent_behavior_pass"] is True
    assert result["final_benchmark_status"] == "PASS"


def test_forbidden_fact_fails_even_when_required_fact_is_present() -> None:
    result = evaluate_benchmark_result(
        case=_case(),
        generated_answer="Mỹ rút quân trong 60 ngày và hoàn tất trong 90 ngày.",
        agent_gate_pass=True,
        external=_external(),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["forbidden_fact_hits"] == ["90 ngày"]
    assert result["final_benchmark_status"] == "FAIL"


def test_missing_external_scores_is_unscored_not_pass() -> None:
    result = evaluate_benchmark_result(
        case=_case(),
        generated_answer="Mỹ rút quân trong vòng 60 ngày.",
        agent_gate_pass=True,
        external=_external(faithfulness=None),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["final_benchmark_status"] == "UNSCORED"
    assert result["final_benchmark_pass"] is False


def test_missing_required_facts_is_not_reported_as_ground_truth_match() -> None:
    result = evaluate_benchmark_result(
        case=_case(required_facts=[], acceptable_variants=[]),
        generated_answer="Một câu trả lời bất kỳ.",
        agent_gate_pass=True,
        external=_external(factual_correctness=False, answer_correctness=0.0),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["ground_truth_status"] == "UNSPECIFIED"
    assert result["final_benchmark_status"] == "FAIL"


def test_missing_external_unsupported_verdict_is_unscored_not_zero() -> None:
    result = evaluate_benchmark_result(
        case=_case(),
        generated_answer="Mỹ rút quân trong vòng 60 ngày.",
        agent_gate_pass=True,
        external=_external(external_unsupported_critical_count=None),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["external_evaluation_complete"] is False
    assert result["final_benchmark_status"] == "UNSCORED"


def test_wrong_route_or_missing_expected_tool_fails_agent_behavior() -> None:
    result = evaluate_benchmark_result(
        case=_case(expected_mode="adaptive", expected_tools=["hybrid_search", "web_search"]),
        generated_answer="Mỹ rút quân trong vòng 60 ngày.",
        agent_gate_pass=True,
        external=_external(),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
    )

    assert result["routing_correct"] is False
    assert result["tool_selection_correct"] is False
    assert result["agent_behavior_pass"] is False
    assert result["final_benchmark_status"] == "FAIL"


def test_agentic_metrics_detect_invalid_unnecessary_and_unhelpful_actions() -> None:
    result = evaluate_benchmark_result(
        case=_case(expected_tools=["hybrid_search"]),
        generated_answer="Mỹ rút quân trong vòng 60 ngày.",
        agent_gate_pass=True,
        external=_external(),
        actual_mode="fast",
        actual_tools=["hybrid_search", "unknown_tool"],
        tool_calls=[
            {"tool_name": "hybrid_search", "status": "success", "error_code": None},
            {"tool_name": "unknown_tool", "status": "error", "error_code": "invalid_tool"},
        ],
        evidence_snapshots=[
            {"round": 1, "coverage": 0.4},
            {"round": 2, "coverage": 0.4},
        ],
        repair_history=[{"unsupported_before": 2, "unsupported_after": 1}],
        budget_violated=False,
    )

    assert result["invalid_tool_call_count"] == 1
    assert result["unnecessary_tool_call_count"] == 1
    assert result["replan_evidence_gain"] == 0.0
    assert result["replan_helpful"] is False
    assert result["repair_success"] is True
    assert result["agent_behavior_pass"] is False


def test_retrieval_metrics_score_relevant_document_rank() -> None:
    result = evaluate_benchmark_result(
        case=_case(relevant_document_ids=["paris-agreement-1973"]),
        generated_answer="Mỹ rút quân trong vòng 60 ngày.",
        agent_gate_pass=True,
        external=_external(),
        actual_mode="fast",
        actual_tools=["hybrid_search"],
        retrieved_source_ids=["other-source", "paris-agreement-1973"],
    )

    assert result["retrieval_recall_at_5"] == 1.0
    assert result["retrieval_mrr_at_10"] == 0.5
    assert result["relevant_source_hit"] is True


def test_external_evaluator_uses_full_retrieved_chunks_before_truncated_citations() -> None:
    contexts = build_evaluation_contexts(
        chunks=[{"content": "Đây là evidence đầy đủ có mốc 60 ngày và ngữ cảnh hỗ trợ."}],
        citations=[{"excerpt": "Đây là evidence..."}],
    )

    assert contexts == ["Đây là evidence đầy đủ có mốc 60 ngày và ngữ cảnh hỗ trợ."]
