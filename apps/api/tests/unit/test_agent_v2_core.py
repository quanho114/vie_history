from __future__ import annotations

import asyncio
import inspect

import pytest

from app.agents.common.cache import architecture_cache_key
from app.agents.common.contracts import PublicAgentResult, adapt_result
from app.agents.v2.evaluator import evaluate_claims, should_publish
from app.agents.v2.deep_research import resolve_deep_mode
from app.agents.v2.evidence_builder import build_evidence_ledger
from app.agents.v2.repair import create_repair_plan
from app.agents.v2.tool_executor import ToolExecutor
from app.agents.v2.workflow import build_agent_graph


def test_public_result_adapter_preserves_api_contract() -> None:
    result = adapt_result(
        {
            "answer": "Cau tra loi",
            "citations": [{"document_id": "doc-1"}],
            "mode": "adaptive",
            "trace": {"events": []},
            "intent": "causal_analysis",
        },
        architecture_version="v2",
    )

    assert isinstance(result, PublicAgentResult)
    assert result.answer == "Cau tra loi"
    assert result.architecture_version == "v2"
    assert result.citations[0]["document_id"] == "doc-1"


def test_cache_key_is_namespaced_by_architecture() -> None:
    assert architecture_cache_key("abc", "v1") != architecture_cache_key("abc", "v2")


def test_deep_mode_falls_back_with_explicit_metadata() -> None:
    assert resolve_deep_mode("deep", enabled=False) == {
        "requested_mode": "deep",
        "executed_mode": "adaptive",
        "fallback_reason": "deep_research_disabled",
    }


def test_arq_ingest_task_accepts_only_persistent_ids() -> None:
    from app.workers.arq_tasks import process_ingest_batch

    parameters = inspect.signature(process_ingest_batch).parameters
    assert "ingest_job_ids" in parameters
    assert "idempotency_key" in parameters
    assert "urls" not in parameters


def test_evidence_builder_deduplicates_and_hashes_content() -> None:
    tool_results = [
        {
            "call_id": "call-1",
            "tool_name": "hybrid_search",
            "status": "success",
            "data": [
                {"document_id": "doc-1", "chunk_id": "chunk-1", "content": "Noi dung goc"},
                {"document_id": "doc-1", "chunk_id": "chunk-1", "content": "Noi dung goc"},
            ],
            "duration_ms": 1,
            "error_code": None,
        }
    ]

    update = build_evidence_ledger(tool_results, [], ["cau hoi 1"])

    assert len(update["evidence_ledger"]) == 1
    assert len(update["evidence_ledger"][0]["content_hash"]) == 64
    assert update["covered_questions"] == ["cau hoi 1"]


@pytest.mark.asyncio
async def test_tool_executor_enforces_budget_and_timeout() -> None:
    async def slow_tool(arguments):
        await asyncio.sleep(0.05)
        return [{"content": arguments["query"]}]

    executor = ToolExecutor(
        tools={"hybrid_search": slow_tool},
        timeout_seconds={"hybrid_search": 0.001},
        max_concurrency=2,
    )
    calls = [
        {"call_id": "1", "tool_name": "hybrid_search", "arguments": {"query": "a"}},
        {"call_id": "2", "tool_name": "hybrid_search", "arguments": {"query": "b"}},
    ]

    results = await executor.execute(calls, remaining_budget=1)

    assert len(results) == 1
    assert results[0]["status"] == "timeout"


def test_evaluator_blocks_unsupported_critical_claim() -> None:
    claims, result = evaluate_claims(
        [{"claim_id": "c1", "text": "Su kien dien ra nam 1954", "importance": "critical", "citation_keys": []}],
        [],
    )

    assert claims[0]["status"] == "unsupported"
    assert result["unsupported_critical_count"] == 1
    assert should_publish(result) is False


def test_evaluator_detects_numeric_contradiction() -> None:
    evidence = build_evidence_ledger(
        [{
            "call_id": "1",
            "tool_name": "hybrid_search",
            "status": "success",
            "data": [{"document_id": "d", "chunk_id": "c", "content": "Su kien dien ra nam 1954"}],
            "duration_ms": 1,
            "error_code": None,
        }],
        [],
        ["q"],
    )["evidence_ledger"]
    claims, result = evaluate_claims(
        [{"claim_id": "c1", "text": "Su kien dien ra nam 1955", "importance": "critical", "citation_keys": ["S1"]}],
        evidence,
    )

    assert claims[0]["status"] == "contradicted"
    assert result["contradiction_count"] == 1


def test_repair_plan_retrieves_for_unsupported_claims_without_evidence() -> None:
    plan = create_repair_plan(
        [{"claim_id": "c1", "text": "Mot claim", "status": "unsupported"}],
        [],
    )

    assert plan["action"] == "retrieve_more"
    assert plan["claim_ids"] == ["c1"]
    assert plan["search_queries"] == ["Mot claim"]


@pytest.mark.asyncio
async def test_workflow_reverifies_after_local_repair() -> None:
    async def search_tool(arguments):
        return [
            {
                "document_id": "doc-1",
                "chunk_id": "chunk-1",
                "content": "Chien thang Dien Bien Phu dien ra nam 1954.",
            }
        ]

    async def composer(query, evidence):
        return "Chien thang Dien Bien Phu dien ra nam 1954 [S1].\nClaim sai khong co nguon."

    async def source_reader(evidence):
        return evidence["content"]

    graph = build_agent_graph(
        executor=ToolExecutor({"hybrid_search": search_tool}),
        composer=composer,
        source_reader=source_reader,
    )
    result = await graph.ainvoke(
        {
            "original_query": "Dien Bien Phu nam nao?",
            "active_query": "Dien Bien Phu nam nao?",
            "execution_mode": "adaptive",
            "research_round": 0,
            "tool_call_count": 0,
            "repair_attempts": 0,
            "evidence_ledger": [],
            "trace": [],
        }
    )

    assert result["repair_attempts"] == 1
    assert "Claim sai" not in result["final_answer"]
    assert result["termination_reason"] == "post_repair_quality_gate_passed"
