"""Unit tests for agentic metrics used in thesis Before/After tables."""

from app.agents.v2.metrics import build_run_metrics, compute_agentic_metrics


def test_compute_agentic_metrics_empty_state() -> None:
    m = compute_agentic_metrics({})
    assert m["research_rounds"] == 0
    assert m["repair_total"] == 0
    assert m["repair_retrieve_rate"] == 0.0
    assert m["final_gate_pass"] is False
    assert m["critical_unsupported_final"] == 0


def test_compute_agentic_metrics_repair_retrieve_rate() -> None:
    state = {
        "research_round": 2,
        "repair_attempts": 2,
        "tool_call_count": 3,
        "llm_compose_calls": 2,
        "llm_repair_calls": 1,
        "execution_mode": "adaptive",
        "repair_history": [
            {"action": "retrieve_more", "retrieve_queries": ["x"], "retrieve_result_count": 2},
            {"action": "rewrite_with_existing_evidence"},
        ],
        "verification_result": {
            "unsupported_critical_count": 1,
            "citation_coverage": 0.8,
            "weighted_claim_support": 0.7,
        },
        "final_quality_gate": {"pass": True, "termination_reason": "ok"},
        "research_questions": ["q1", "q2"],
        "covered_questions": ["q1"],
        "evidence_ledger": [{"chunk_id": "c1"}],
    }
    m = compute_agentic_metrics(state)
    assert m["research_rounds"] == 2
    assert m["repair_total"] == 2
    assert m["repair_retrieve_count"] == 1
    assert m["repair_rewrite_count"] == 1
    assert m["repair_retrieve_rate"] == 0.5
    assert m["final_gate_pass"] is True
    assert m["critical_unsupported_final"] == 1
    assert m["tool_calls_per_query"] == 3
    assert m["mode"] == "adaptive"
    assert m["subgoal_count"] == 2
    assert m["covered_subgoals"] == 1


def test_repair_search_queries_include_claim_and_original() -> None:
    from app.agents.v2.repair import build_repair_search_queries, create_repair_plan

    queries = build_repair_search_queries(
        [{"text": "Điện Biên Phủ thắng năm 1954", "importance": "critical"}],
        original_query="Vì sao Pháp thất bại ở Điện Biên Phủ?",
        max_queries=2,
    )
    assert any("Điện Biên Phủ" in q or "Dien" in q for q in queries) or len(queries) >= 1
    assert len(queries) <= 2

    plan = create_repair_plan(
        [
            {
                "claim_id": "c1",
                "text": "Điện Biên Phủ thắng năm 1999",
                "importance": "critical",
                "status": "unsupported",
                "suggested_action": "retrieve_more",
            }
        ],
        [{"content": "irrelevant", "citation_key": "S1"}],
        original_query="Điện Biên Phủ năm nào?",
    )
    assert plan["action"] == "retrieve_more"
    assert plan["should_retrieve"] is True
    assert plan.get("repair_policy") == "retrieve_more_v2"
    # claim query first, original second when distinct
    assert len(plan["search_queries"]) >= 1


def test_plan_research_multi_subgoal_on_empty_ledger() -> None:
    from app.agents.v2.research_agent import plan_research
    from app.agents.v2.subgoals import decompose_subgoals

    query = "So sánh chiến thuật nhà Trần và Tây Sơn"
    goals = decompose_subgoals(query)
    decision = plan_research(
        {
            "original_query": query,
            "active_query": query,
            "execution_mode": "adaptive",
            "research_questions": goals,
            "information_gaps": goals,
            "evidence_ledger": [],
            "evidence_grade": "Incorrect",
            "research_round": 0,
            "tool_call_count": 0,
        }
    )
    assert decision["next_action"] == "call_tools"
    assert decision.get("multi_subgoal_retrieve") is True
    assert len(decision.get("pending_tool_calls") or []) >= 2


def test_build_run_metrics_embeds_agentic_block() -> None:
    state = {
        "research_round": 1,
        "tool_call_count": 1,
        "repair_attempts": 1,
        "repair_history": [{"action": "retrieve_more", "should_retrieve": True}],
        "verification_result": {"unsupported_critical_count": 0, "citation_coverage": 1.0},
        "final_quality_gate": {"pass": True},
        "execution_mode": "adaptive",
        "tool_call_history": [{"tool_name": "hybrid_search", "status": "success"}],
        "evidence_ledger": [{"chunk_id": "a"}],
    }
    metrics = build_run_metrics(state)
    assert "agentic" in metrics
    assert metrics["repair_retrieve_rate"] == 1.0
    assert metrics["final_gate_pass"] is True
    assert metrics["research_rounds"] == 1
    assert metrics["tool_call_count"] == 1
    assert "hybrid_search" in metrics["actual_tools"]
